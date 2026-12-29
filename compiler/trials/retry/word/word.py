"""Prove a spare word from the entire closed set of terminal scalar operands."""
from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"route"))
import route
from route import join,passing,need

MAX = 2**64-1
LIMIT = 256
VALUE = re.compile(r"^return \(NvRouteResult\)\{true,\(\(size_t\)UINT64_C\(([0-9]+)\)\)\};$",re.M)
PLAIN = "return (NvRouteResult){false,0};"
HEADER = "typedef struct { bool has_arg; size_t arg; } NvRouteResult;\n"


def choose(c,info):
    leaf, = [name for name,flag in info["leaves"].items() if flag]
    root = info["root"]
    known = passing.closed(c,8192,16)
    reached = {root}
    for key in reversed(known):
        if key in reached:
            reached.update(known[key].children)
    internal,leaves = route.classify(c,known,root,reached)
    need(leaves==info["leaves"] and len(internal)==info["routes"])
    values = Counter()
    for key,edges in internal.items():
        count = 0
        for statement in passing.nodes(c.fns[key][3]):
            if statement.op!="return":
                continue
            call = statement.args[0]
            target,args = call.args
            if target.args[0]!=leaf:
                continue
            need(len(args)==2)
            x = args[1]
            need(x.op=="literal" and len(x.args)==1)
            token = x.args[0]
            need(type(token) is str and re.fullmatch(r"[0-9]{1,20}",token))
            value = int(token)
            need(value<=MAX and str(value)==token)
            count += 1
            values[value] += 1
        need(edges[leaf]==count)
    need(0<sum(values.values())<=LIMIT)
    # Among n+1 small words, at least one is absent from n operands.
    sentinel = next(i for i in range(len(values)+1) if i not in values)
    need(sentinel<=LIMIT and sentinel not in values)
    other, = [name for name,flag in leaves.items() if not flag]
    return values,sentinel,leaf,sum(edges[other] for edges in internal.values())


def once(code,before,after):
    need(code.count(before)==1)
    return code.replace(before,after)


def encode(c,unit,info):
    values,sentinel,leaf,plain = choose(c,info)
    need(unit.count(PLAIN)==plain and plain>0)
    need(Counter(int(x) for x in VALUE.findall(unit))==values)
    code = once(unit,HEADER,"")
    need(code.count("static NvRouteResult route_")==info["routes"])
    code = code.replace("static NvRouteResult route_","static size_t route_")
    code = VALUE.sub(r"return ((size_t)UINT64_C(\1));",code)
    code = code.replace(PLAIN,"return ((size_t)UINT64_C("+str(sentinel)+"));")
    code = once(code,"NvRouteResult exit_value =","size_t exit_value =")
    code = once(code,"if (exit_value.has_arg) {",
                "if (exit_value != ((size_t)UINT64_C("+str(sentinel)+"))) {")
    code = once(code,"slot_"+leaf+"(slot,exit_value.arg);","slot_"+leaf+"(slot,exit_value);")
    need("NvRouteResult" not in code and "exit_value." not in code)
    need(code.count("\n")==unit.count("\n")-1)
    plan = dict(info,sentinel=sentinel,codes=sorted(values),sites=sum(values.values()),
                plain=plain,lines=info["lines"]-1)
    return code,plan


def emit(text,owner,*,guard=False,word=True):
    c = join.Capture(text,opt_ranges=True)
    unit,info = route.prepare(c,owner,guard=guard)
    if word and info:
        try:
            return encode(c,unit,info)
        except route.REFUSAL:
            pass
    return unit,{}
