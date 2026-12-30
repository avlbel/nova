"""Remove proven +1 checks in a closed private transition, never in the public API."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"word"))
import word
from word import join,passing,need


def literal(x,value):
    return x.op=="literal" and x.args==(str(value),)


def name(x):
    need(x.op=="id")
    return x.args[0]


def increments(x,base,field=None):
    if x.op!="binary" or x.args[0]!="+" or not literal(x.args[2],1):
        return False
    read = x.args[1]
    if field is not None:
        if read.op!="field" or read.args[1]!=field:
            return False
        read = read.args[0]
    return read.op=="id" and read.args==(base,)


def initial(c,record,x):
    if x.op=="call":
        ctor = name(x.args[0])
        need(ctor in c.fns)
        _,params,r,body = c.fns[ctor]
        need(r==record and set(params.values())<={"usize"})
        need(len(body)==1 and body[0].op=="return")
        x = body[0].args[0]
    need(x.op=="record" and x.args[0]==record)
    return {f for f,value in x.args[1] if literal(value,0) and c.records[record][f]=="usize"}


def owner_fields(c,root,*,owner=None,array=False):
    _,params,record,body = c.fns[c.focus if owner is None else owner]
    need(record==c.fns[root][2] and set(params.values()) <= {"usize","&Array<usize>"})
    need(4<=len(body)<=16 and body[-1].op=="return" and body[-2].op=="while")
    declarations = body[:-2]
    need(all(x.op in ("let","var") for x in declarations))
    state = name(body[-1].args[0])
    cond,steps,other = body[-2].args
    need(not other and 2<=len(steps)<=32)
    need(cond.op=="binary" and cond.args[0]=="<")
    cursor = name(cond.args[1])
    end = cond.args[2]
    if array:
        need(end.op=="field" and end.args[1]=="len")
        limit = name(end.args[0])
        need(params.get(limit)=="&Array<usize>")
    else:
        limit = name(end)
        need(params.get(limit)=="usize")
    bindings = [*params,*(n.args[0] for n in passing.nodes(body) if n.op in ("let","var"))]
    need(len(bindings)==len(set(bindings)) and len({cursor,state,limit})==3)
    decl = {n.args[0]:n for n in declarations if n.op=="var"}
    need(cursor in decl and state in decl and literal(decl[cursor].args[2],0))
    need(steps[-1].op=="assign" and name(steps[-1].args[0])==cursor)
    need(increments(steps[-1].args[1],cursor))
    updates = []
    for line in steps[:-1]:
        need(line.op in ("let","var","assign"))
        if line.op=="assign":
            lhs,rhs = line.args
            var = name(lhs)
            need(var not in (cursor,limit))
            if var==state:
                need(rhs.op=="call" and name(rhs.args[0])==root and name(rhs.args[1][0])==state)
                updates.append(rhs)
    need(len(updates)==1)
    # No aliases or hidden calls, including from the constructor operands.
    init = decl[state].args[2]
    for node in passing.nodes(body):
        if node.op=="call":
            need(node is updates[0] or node is init)
        need(node.op!="unary" or not node.args[0].startswith("&"))
    return initial(c,record,init)


def maximum(body,sites,costs,after=0):
    """Bound increments along a path. A return does not flow into the suffix."""
    def calls(expr):
        result = 0
        for node in passing.nodes(expr):
            if node.op=="call":
                target = name(node.args[0])
                need(target in costs)
                result += costs[target]
        return result

    bound = after
    for line in reversed(body):
        args = line.args
        if line.op=="if":
            bound = calls(args[0])+max(maximum(arm,sites,costs,bound) for arm in args[1:])
        elif line.op=="return":
            bound = calls(args[0])
        else:
            need(line.op in ("var","let","assign"))
            bound += calls(line)+int(id(line) in sites)
        bound = min(2,bound)
    return bound


def node_proof(c,root,zero):
    """Precondition: the tree has already passed closed private state lowering."""
    zero = set(zero)
    known = passing.closed(c,8192,16)
    reached = {root}
    for key in reversed(known):
        if key in reached:
            reached.update(known[key].children)
    hits = defaultdict(dict)
    for key in reached:
        need(key in known)
        body = c.fns[key][3]
        calls = Counter()
        for line in passing.nodes(body):
            if line.op=="call":
                calls[name(line.args[0])] += 1
            if line.op!="assign":
                continue
            lhs,rhs = line.args
            if lhs.op=="id":
                # The checked private lowering permits only a transfer of the active record.
                need(rhs.op in ("id","call"))
                continue
            need(lhs.op=="field")
            obj,f = lhs.args
            if f not in zero or literal(rhs,0):
                continue
            if increments(rhs,name(obj),f):
                hits[f][id(line)] = (key,rhs)
            else:
                zero.discard(f)
        need(calls==Counter(known[key].children))

    proven = {}
    for f in sorted(zero.intersection(hits)):
        costs = {}
        for k in known:
            if k in reached:
                costs[k] = maximum(c.fns[k][3],hits[f],costs)
        if costs[root]==1:
            proven[f] = list(hits[f].values())
    need(proven)
    return proven


def proof(c,root):
    proven = node_proof(c,root,owner_fields(c,root))
    return {f:sorted(expr.pos for _,expr in hits) for f,hits in proven.items()}


UPDATE = re.compile(
    r"^size_t (t[0-9]+) = \(\*slot\)\.f_(\w+);\n"
    r'_Static_assert\(UINT64_C\(1\)<=SIZE_MAX,"usize literal"\);\n'
    r'(check\(\1<=SIZE_MAX-\(\(size_t\)UINT64_C\(1\)\),"overflow","([0-9]+:[0-9]+)"\);\n)'
    r"size_t (t[0-9]+) = \1 \+ \(\(size_t\)UINT64_C\(1\)\);\n"
    r"slot->f_\2=\5;$",re.M|re.ASCII)


def remove(code,proven):
    expected = Counter((f,pos) for f in proven for pos in proven[f])
    need(set(expected.values())=={1})
    seen = Counter()
    def replace(m):
        key = m[2],m[4]
        if key not in expected:
            return m[0]
        seen[key] += 1
        check = m[3]
        need(code.count(check)==1)
        return m[0].replace(check,"")
    result = UPDATE.sub(replace,code)
    need(seen==expected and result.count("\n")==code.count("\n")-len(expected))
    return result


def emit(text,owner,*,guard=False):
    c = join.Capture(text,opt_ranges=True)
    unit,plan = word.route.prepare(c,owner,guard=guard)
    if not plan:
        return unit,{}
    try:
        unit,info = word.encode(c,unit,plan)
        proven = proof(c,info["root"])
        after = remove(unit,proven)
        n = sum(map(len,proven.values()))
        return after,dict(info,fields=sorted(proven),sites_by_field=proven,
                          removed=n,lines=info["lines"]-n,saved_fields=info["fields"])
    except word.route.REFUSAL:
        return unit,{}
