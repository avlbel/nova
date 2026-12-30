"""Remove checks for proven expressions only on private copies of a closed call tree."""
from collections import Counter, defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"bound"))
import bound
from bound import passing, need


def selected(lines,sites,requested):
    """Match identities bijectively. Never infer a guard from text or source position."""
    indices = [i for i,node in sites.items() if node in requested]
    need(all(0<=i<len(lines) for i in indices))
    need(Counter(sites[i] for i in indices)==Counter(requested))
    return frozenset(indices)


class Private(passing.Private):
    def __init__(self,c,key,requested):
        super().__init__(c,key)
        self.requested = requested

    def lower(self,body):
        exits = super().lower(body)
        if body is self.body and self.requested:
            remove = selected(self.lines,self.arithmetic_sites,self.requested)
            self.lines[:] = [line for i,line in enumerate(self.lines) if i not in remove]
        return exits


def choose(c,code,owner,*,levels=0):
    """Accept the ordinary carry transition before considering removal of arithmetic checks."""
    carry,plan = passing.choose(c,code,owner,levels=levels)
    if not plan:
        return carry,{}
    key, = plan[owner]
    try:
        zero = bound.owner_fields(c,key,owner=owner,array=True)
        proof = bound.node_proof(c,key,zero)
        by_function = defaultdict(set)
        positions = {}
        for field,hits in proof.items():
            positions[field] = sorted(expr.pos for _,expr in hits)
            for fn,expr in hits:
                need(id(expr) not in by_function[fn])
                by_function[fn].add(id(expr))
        pending = dict(by_function)
        def factory(comp,name):
            return Private(comp,name,pending.pop(name,()))

        out,report = passing.choose(c,code,owner,private=factory,levels=levels)
        need(report and not pending)
        info = report[owner][key]
        removed = sum(map(len,positions.values()))
        need(plan[owner][key]==dict(info,lines=info["lines"]+removed))
        info.update(removed=removed,sites=positions,
                    functions={k:len(v) for k,v in sorted(by_function.items())})
        return out,report
    except (passing.Skip,passing.Error,RecursionError):
        return carry,{}


def emit(text,owner,*,levels=0):
    c = passing.Compiler(text,opt_ranges=True)
    return choose(c,c.build(library=True),owner,levels=levels)
