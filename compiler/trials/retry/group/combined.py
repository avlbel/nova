"""Private mutually exclusive increments. No edits to parsed nodes or public bodies."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/d) for d in ("counts","classify")]
import transition as t
from transition import bound, passing, need
from lookup import predicate
from syntax01 import Node

MODES = "table","fold","compute"


@dataclass
class Group:
    first: int
    clauses: list
    param: str
    state: str
    target: str
    fields: tuple
    table: bytes
    above: int


def shape(line):
    if line.op!="if":
        return False
    _,yes,no = line.args
    return not no and len(yes)==2 and yes[0].op=="assign" and yes[1].op=="return"


def discover(c,root,requested):
    _,params,record,body = c.fns[root]
    groups = [list(items) for match,items in groupby(body,shape) if match]
    runs = [g for g in groups if len(g)>=3]
    need(len(runs)==1 and len(runs[0])<=8)
    clauses, = runs
    first = next(i for i,line in enumerate(body) if line is clauses[0])
    states,targets,fields,params_read = set(),set(),[],set()
    for line in clauses:
        cond,(write,ret),_ = line.args
        lhs,rhs = write.args
        need(lhs.op=="field" and id(rhs) in requested)
        obj,field = lhs.args
        state = bound.name(obj)
        need(c.records[record][field]=="usize" and bound.increments(rhs,state,field))
        fields.append(field)
        call = ret.args[0]
        need(call.op=="call" and len(call.args[1])==1)
        need(bound.name(call.args[1][0])==state)
        states.add(state)
        targets.add(bound.name(call.args[0]))
        params_read.update(bound.name(n) for n in passing.nodes([cond]) if n.op=="id")
    need(len(states)==len(targets)==len(params_read)==1 and len(fields)==len(set(fields)))
    state, = states
    target, = targets
    param, = params_read
    need(params.get(param)=="usize")
    for x in passing.nodes(body):
        if x.op in ("let","var"):
            need(x.args[0]!=param)
        if x.op=="assign" and x.args[0].op=="id":
            need(bound.name(x.args[0])!=param)
        need(x.op!="unary" or not x.args[0].startswith("&"))
    tests = [predicate(line.args[0],param) for line in clauses]

    def mask(value):
        m = sum(int(test(value))<<i for i,test in enumerate(tests))
        need(not (m & (m-1)))
        return m

    return Group(first,clauses,param,state,target,tuple(fields),bytes(map(mask,range(256))),mask(256))


class Combined(t.Private):
    """Reuse the checked slot discipline and arithmetic site validation."""
    def __init__(self,c,key,requested,group,mode):
        super().__init__(c,key,requested)
        self.mode,self.group = mode,group
        self.conditions = [line.args[0] for line in group.clauses]
        self.bits = {}
        self.mask_ready = False
        self.marker = None
        if mode=="table":
            self.bits = {id(test):i for i,test in enumerate(self.conditions)}
        else:
            writes = [line.args[1][0] for line in group.clauses]
            self.bits = {id(line.args[1].args[2]):i for i,line in enumerate(writes)}
            self.marker = Node(group.clauses[0].pos,"id",("mask",))
            branch = Node(self.marker.pos,"if",(self.marker,[group.clauses[0].args[1][1]],[]))
            i = group.first
            self.body = [*self.body[:i],*writes,branch,*self.body[i+len(writes):]]
        need(len(self.bits)==len(group.fields))

    def mask(self):
        if self.mask_ready:
            return
        need(self.current==self.group.state)
        self.mask_ready = True
        if self.mode=="compute":
            pieces = []
            for i,test in enumerate(self.conditions):
                result = super().value(test,"bool")
                pieces.append(f"((unsigned){result.c} << {i})")
            self.emit("unsigned selected = "+" | ".join(pieces)+";")
        else:
            values = self.group.table
            self.emit("static const unsigned char category[256] = {")
            for i in range(0,len(values),16):
                self.emit("    "+",".join(map(str,values[i:i+16]))+",")
            self.emit("};")
            name = "v_"+self.group.param
            self.emit(f"unsigned selected = {name} < 256 ? category[{name}] : {self.group.above};")

    def value(self,x,want=None,*,checked_by_callee=False):
        if x is self.marker and self.marker is not None:
            need(want=="bool" and self.mask_ready and not self.bits)
            self.marker = None
            return self.temp("bool","selected != 0")
        if id(x) in self.bits:
            self.mask()
            bit = self.bits.pop(id(x))
            if self.mode=="table":
                need(want=="bool")
                return self.temp("bool",f"(selected & {1<<bit}u) != 0")
            need(want=="usize" and bound.literal(x,1))
            self.intervals[id(x)] = (0,1)
            return self.temp("usize",f"(size_t)((selected >> {bit}) & 1u)")
        return super().value(x,want,checked_by_callee=checked_by_callee)

    def definition(self,force):
        code = super().definition(force)
        need(self.mask_ready and not self.bits and self.marker is None)
        return code


def choose(c,code,owner,mode):
    need(mode in MODES)
    base,plan = t.choose(c,code,owner,levels=1)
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
        group = discover(c,key,pending[key])
        def factory(comp,name):
            ids = pending.pop(name,())
            if name==key:
                return Combined(comp,key,ids,group,mode)
            return t.Private(comp,name,ids)

        out,report = passing.choose(c,code,owner,levels=1,private=factory)
        need(report and not pending)
        info = report[owner][key]
        prev = plan[owner][key]
        need(all(prev[k]==v for k,v in info.items() if k!="lines"))
        info.update(mode=mode,fields_by_bit=list(group.fields),target=group.target,
                    above=group.above,removed=prev["removed"],sites=prev["sites"])
        return out,report
    except (passing.Skip,passing.Error,RecursionError):
        return base,{}


def emit(text,owner,mode):
    c = passing.Compiler(text,opt_ranges=True)
    return choose(c,c.build(library=True),owner,mode)
