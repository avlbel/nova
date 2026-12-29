"""Merge identical tail calls to a private procedure with already computed operands."""
from copy import copy
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"stride"))
from stride import Capture, Unknown, passing, specialize

need = passing.require
LABEL = "nv_join_call"


def tails(body):
    """The common exit must be the last top-level statement."""
    def returns(stmts):
        for s in stmts:
            if s.op=="return":
                yield s.args[0]
            elif s.op=="if":
                yield from returns(s.args[1])
                yield from returns(s.args[2])
    need(body and body[-1].op=="return")
    hits = list(returns(body))
    need(len(hits)>=2 and hits[-1] is body[-1].args[0])
    signature = None
    for call in hits:
        need(call.op=="call")
        target,args = call.args
        need(target.op=="id" and args and all(x.op=="id" for x in args))
        site = target.args[0],tuple(x.args[0] for x in args)
        if signature is None:
            signature = site
        need(site==signature)
    return hits


class Join(passing.Private):
    def __init__(self,c,key):
        super().__init__(c,key)
        self.sites = tails(self.body)
        self.original = self.env.copy()
        self.seen = []
        self.record_ref = None

    def transfer(self,x,pointer="slot"):
        if not any(x is site for site in self.sites):
            return super().transfer(x,pointer)
        need(self.update and pointer=="slot")
        _,source,rest,types,_ = self.signature(x,True)
        need(self.is_active(source) and len(rest)==len(types))
        # Compare bindings, not only spellings. A branch-local alias must not
        # jump over the declaration which provides the final argument.
        if self.record_ref is None:
            self.record_ref = self.env[self.current]
        need(self.env[self.current] is self.record_ref)
        for arg,t in zip(rest,types,strict=True):
            ident = arg.args[0]
            need(t in passing.SCALAR and ident in self.original)
            need(self.env.get(ident) is self.original[ident] and self.original[ident].t==t)
        self.seen.append(id(x))
        if x is self.sites[-1]:
            self.emit(LABEL+": ;")
            super().transfer(x,pointer)
        else:
            self.emit("goto "+LABEL+";")


def change(c,unit,root,info):
    need(LABEL not in unit)
    known = passing.closed(c,8192,16)
    reached = {root}
    for key in reversed(known):
        if key in reached:
            reached.update(known[key].children)
    local = copy(c)
    local.slots = {}
    definitions = []
    for key in known:
        if key not in reached:
            continue
        if key==root:
            joined = Join(copy(local),root)
        proc = passing.Private(local,key)
        raw = proc.definition(force=False)
        definitions.append(raw)
        local.slots[key] = proc.record, proc.update
        if key==root:
            break
    need(key==root and len(definitions)==info["definitions"])
    old = "".join(definitions)
    need(unit.count(old)==1 and info["lines"]==old.count("\n"))
    new = joined.definition(force=False)
    need(joined.seen==list(map(id,joined.sites)))
    need(joined.saves==proc.saves and joined.fields==proc.fields)
    need(new.count("goto "+LABEL+";")==len(joined.sites)-1)
    need(new.count(LABEL+": ;")==1)
    target = joined.sites[-1].args[0].args[0]
    call = "slot_"+target+"("
    need(raw.count(call)==len(joined.sites) and new.count(call)==1)
    total = info["lines"]-raw.count("\n")+new.count("\n")
    need(total<=32768)
    code = unit.replace(old,"".join(definitions[:-1])+new)
    need(code.count(new)==1 and code.replace(new,raw)==unit)
    return code,dict(root=root,target=target,sites=len(joined.sites),lines=total,
                     fields=info["fields"],copies=info["copies"])


def emit(text,owner,*,guard=False,fold=True):
    c = Capture(text,opt_ranges=True)
    c.focus = owner
    stock = c.build(library=True)
    unit,plan = passing.choose(c,stock,owner)
    if not plan:
        return stock,{}
    if guard:
        try:
            unit,_ = specialize(c,unit,"carry",True)
        except (Unknown,passing.Skip):
            return unit,{}
    if not fold:
        return unit,{}
    (root,info), = plan[owner].items()
    try:
        return change(c,unit,root,info)
    except (passing.Skip,passing.Error,RecursionError):
        return unit,{}
