"""Factor two shared final updates out of a closed private transition."""
from collections import Counter, defaultdict
from copy import copy
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"tail"))
import join
from join import passing, need

RESULT = "NvRouteResult"
PREFIX = "route_"
REFUSAL = (passing.Skip,passing.Error,RecursionError)
RETURN = re.compile(r"^slot_(\w+)\(slot(,[^;\n]+)?\);\nreturn;$",re.M)


def classify(c,known,root,reached):
    """Classify the last call in each return, separately from calls in its arguments."""
    pending = [root]
    leaves, internal = {},{}
    callers = defaultdict(set)
    while pending:
        key = pending.pop()
        if key in internal or key in leaves:
            continue
        need(key in reached)
        _,params,t,body = c.fns[key]
        need(t==c.fns[root][2])
        ends = [node.args[0] for node in passing.nodes(body) if node.op=="return"]
        need(ends)
        if not known[key].children:
            need(all(x.op=="id" for x in ends))
            args = list(params.values())[1:]
            need(args in ([],["usize"]))
            leaves[key] = bool(args)
        else:
            targets = []
            for x in ends:
                need(x.op=="call" and x.args[0].op=="id")
                target = x.args[0].args[0]
                targets.append(target)
                callers[target].add(key)
                pending.append(target)
            internal[key] = Counter(targets)
    need(root in internal and sorted(leaves.values())==[False,True])
    need(all(len(callers[k])>=2 for k in leaves))
    # No extra caller may depend on the old signature or consume an
    # already-finalized state in the middle of argument preparation.
    for key in reached:
        counts = Counter(k for k in known[key].children if k in internal or k in leaves)
        need(counts==internal.get(key,Counter()))
    return internal,leaves


def lower(key,raw,ends,leaves,joined):
    expected = ends.copy()
    if joined:
        need(key==joined["root"])
        early = "goto "+join.LABEL+";\nreturn;"
        need(raw.count(early)==joined["sites"]-1)
        raw = raw.replace(early,"goto "+join.LABEL+";")
        expected[joined["target"]] -= joined["sites"]-1
    seen = Counter()

    def tail(match):
        name,args = match.groups()
        need(name in expected)
        seen[name] += 1
        if name in leaves:
            need(bool(args)==leaves[name])
            if args:
                # One scalar produced by the checked private lowering.
                need("," not in args[1:])
                value = "true,"+args[1:]
            else:
                value = "false,0"
            return "return ("+RESULT+"){"+value+"};"
        return "return "+PREFIX+name+"(slot"+(args or "")+");"

    head = "static void slot_"+key+"("
    need(raw.startswith(head))
    result = RETURN.sub(tail,raw)
    need(seen==expected and "return;" not in result)
    return "static "+RESULT+" "+PREFIX+key+"("+result[len(head):]


def end_function(c,root,leaves,raw):
    yes, = [name for name,flag in leaves.items() if flag]
    no, = [name for name,flag in leaves.items() if not flag]
    header = raw.split("\n",1)[0]
    params = list(c.fns[root][1])[1:]
    args = "".join(",v_"+arg for arg in params)
    return (header+"\n"+RESULT+" exit_value = "+PREFIX+root+"(slot"+args+");\n"
            "if (exit_value.has_arg) {\nslot_"+yes+"(slot,exit_value.arg);\n"
            "} else {\nslot_"+no+"(slot);\n}\n}\n")


def change(c,unit,root,info,joined):
    need(RESULT not in unit and PREFIX not in unit)
    known = passing.closed(c,8192,16)
    reached = {root}
    for key in reversed(known):
        if key in reached:
            reached.update(known[key].children)
    internal,leaves = classify(c,known,root,reached)
    local = copy(c)
    local.slots = {}
    original = []
    updated = ["typedef struct { bool has_arg; size_t arg; } "+RESULT+";\n"]
    for key in known:
        if key not in reached:
            continue
        common = joined if key==root else {}
        cls = join.Join if common else passing.Private
        proc = cls(local,key)
        raw = proc.definition(force=False)
        original.append(raw)
        local.slots[key] = proc.record, proc.update
        if key in internal:
            updated.append(lower(key,raw,internal[key],leaves,common))
        else:
            updated.append(raw)
        if key==root:
            updated.append(end_function(c,root,leaves,raw))
            break
    before,after = "".join(original),"".join(updated)
    need(len(original)==info["definitions"] and key==root)
    need(unit.count(before)==1 and after.count("\n")<=32768)
    code = unit.replace(before,after)
    need(code.count(after)==1 and code.replace(after,before)==unit)
    for name in internal:
        # Only the root retains a void entry and a call from the loop.
        need(code.count("slot_"+name+"(")==(2 if name==root else 0))
    for name in leaves:
        need(code.count("slot_"+name+"(")==2)
    return code,dict(root=root,leaves=leaves,routes=len(internal),lines=after.count("\n"),
                     joined=bool(joined),copies=info["copies"],fields=info["fields"])


def emit(text,owner,*,guard=False,route=True):
    c = join.Capture(text,opt_ranges=True)
    return prepare(c,owner,guard=guard,route=route)


def prepare(c,owner,*,guard=False,route=True):
    c.focus = owner
    stock = c.build(library=True)
    unit,plan = passing.choose(c,stock,owner)
    if not plan:
        return stock,{}
    if guard:
        try:
            unit,_ = join.specialize(c,unit,"carry",True)
        except (join.Unknown,passing.Skip):
            return unit,{}
    (root,info), = plan[owner].items()
    joined = {}
    try:
        unit,joined = join.change(c,unit,root,info)
    except REFUSAL:
        pass
    if route:
        try:
            return change(c,unit,root,info,joined)
        except REFUSAL:
            pass
    return unit,{}
