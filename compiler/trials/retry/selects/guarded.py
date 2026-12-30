"""Predicate only checked scalar field updates in the suffix of one dispatch."""
from collections import Counter, defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"group"))
import combined as g
from combined import bound, passing, need, Node

MODES = "expanded","inner","select"


class Suffix(g.Combined):
    def __init__(self,c,key,requested,group,mode,proof):
        super().__init__(c,key,set(requested),group,"fold")
        self.form = mode
        self.proof = proof
        self.consumed = Counter()
        self.expanded = []
        self.root = key
        self.tail = self.body[group.first+len(group.fields)+1:]
        need(1<=len(self.tail)<=3 and self.tail[-1].op=="return")
        self.stop = Node(self.tail[-1].pos,"id",("finish",))
        self.body = [*self.body[:group.first+len(group.fields)],Node(self.stop.pos,"return",(self.stop,))]
        self.suffix_sites = set()
        need(all(t=="usize" for t in c.records[self.record].values()))

    def read(self,x,active,args):
        if x.op=="field":
            obj,name = x.args
            need(bound.name(obj)==active and name in self.comp.records[self.record])
            return "slot->f_"+name
        if x.op=="id":
            key = bound.name(x)
            need(key in args)
            return args[key]
        need(x.op=="literal" and x.args[0] in tuple(map(str,range(256))))
        return "((size_t)"+x.args[0]+")"

    def test(self,x,active,args):
        need(x.op=="binary")
        op,left,right = x.args
        if op in ("&&","||"):
            a,b = (self.test(v,active,args) for v in (left,right))
        else:
            need(op in ("==","!=",">","<",">=","<="))
            a,b = (self.read(v,active,args) for v in (left,right))
        return f"({a} {op} {b})"

    def conjunction(self,outer,cond):
        return f"({outer}) && {cond}"

    def write(self,fn,line,active,args,outer):
        cond = None
        if line.op=="if":
            x,yes,no = line.args
            need(not no and len(yes)==1)
            cond = self.test(x,active,args)
            line = yes[0]
        need(line.op=="assign")
        lhs,rhs = line.args
        need(lhs.op=="field")
        dst = self.read(lhs,active,args)
        guard = outer
        if cond is not None:
            if self.form=="expanded":
                self.emit(f"if ({cond}) {{")
            else:
                guard = self.temp("bool",self.conjunction(outer,cond) if outer else cond).c
        if bound.increments(rhs,active,lhs.args[1]):
            site = fn,id(rhs)
            need(site in self.proof and not self.consumed[site])
            self.consumed[site] += 1
            if fn==self.root:
                need(id(rhs) in self.requested)
                self.requested.remove(id(rhs))
                self.suffix_sites.add(id(rhs))
            value = f"(size_t)({guard})" if guard else "1"
            self.emit(f"{dst} += {value};")
        else:
            value = self.read(rhs,active,args)
            self.emit(f"{dst} = ({guard}) ? {value} : {dst};" if guard else f"{dst} = {value};")
        if cond is not None and self.form=="expanded":
            self.emit("}")

    def leaf(self,fn,outer,late=None):
        need(fn not in self.expanded and self.comp.slots.get(fn)==(self.record,True))
        self.expanded.append(fn)
        _,params,record,body = self.comp.fns[fn]
        expected = [self.record]+(["usize"] if late else [])
        need(record==self.record and list(params.values())==expected)
        need(3<=len(body)<=10 and body[0].op=="var" and body[-1].op=="return")
        active,_,initial = body[0].args
        need(bound.name(initial)==next(iter(params)) and active not in params)
        need(bound.name(body[-1].args[0])==active)
        args = {list(params)[1]:late} if late else {}
        for line in body[1:-1]:
            self.write(fn,line,active,args,outer)

    def transfer(self,x,pointer="slot"):
        if x is not self.stop:
            return super().transfer(x,pointer)
        need(pointer=="slot" and self.current==self.group.state and self.marker is not None)
        self.stop = None
        take = self.value(self.marker,"bool").c
        predicated = self.form=="select"
        if not predicated:
            self.emit(f"if ({take}) {{")
        self.leaf(self.group.target,take if predicated else None)
        if not predicated:
            self.emit("} else {")
        remaining = "!"+take if predicated else None
        params = {self.group.param:"v_"+self.group.param}
        for line in self.tail[:-1]:
            need(line.op=="if")
            self.write(self.root,line,self.current,params,remaining)
        ret = self.tail[-1].args[0]
        need(ret.op=="call" and len(ret.args[1])==2)
        nested,late = ret.args[1]
        need(nested.op=="call" and len(nested.args[1])==1)
        need(bound.name(nested.args[1][0])==self.current and late.op=="field")
        saved = self.temp("usize",self.read(late,self.current,{})).c
        self.fields += 1
        self.leaf(bound.name(nested.args[0]),remaining)
        self.leaf(bound.name(ret.args[0]),remaining,saved)
        if not predicated:
            self.emit("}")

    def definition(self,force):
        code = super().definition(force)
        need(self.stop is None and len(self.expanded)==3)
        need(not self.suffix_sites.intersection(self.arithmetic_sites.values()))
        expected = {site for site in self.proof if site[0] in self.expanded}
        expected.update((self.root,node) for node in self.suffix_sites)
        need(self.consumed==Counter(expected))
        return code


def choose(c,code,owner,mode,*,suffix=Suffix):
    need(mode in MODES)
    base,plan = g.choose(c,code,owner,"fold")
    if not plan:
        return base,{}
    key, = plan[owner]
    try:
        zero = bound.owner_fields(c,key,owner=owner,array=True)
        proof = bound.node_proof(c,key,zero)
        pending = defaultdict(set)
        for hits in proof.values():
            for fn,expr in hits:
                need(id(expr) not in pending[fn])
                pending[fn].add(id(expr))
        sites = {(fn,node) for fn,ids in pending.items() for node in ids}
        group = g.discover(c,key,pending[key])
        roots = []
        def factory(comp,name):
            ids = pending.pop(name,())
            if name==key:
                proc = suffix(comp,key,ids,group,mode,sites)
                roots.append(proc)
                return proc
            return g.t.Private(comp,name,ids)

        out,report = passing.choose(c,code,owner,levels=1,private=factory)
        need(report and not pending and len(roots)==1)
        info = report[owner][key]
        prev = plan[owner][key]
        need(all(prev[k]==v for k,v in info.items() if k!="lines"))
        proc, = roots
        info.update(mode=mode,expanded_calls=proc.expanded,tail_checks=len(proc.consumed),
                    root_checks=len(proc.suffix_sites),sites=prev["sites"])
        return out,report
    except (passing.Skip,passing.Error,RecursionError):
        return base,{}


def emit(text,owner,mode):
    c = passing.Compiler(text,opt_ranges=True)
    return choose(c,c.build(library=True),owner,mode)
