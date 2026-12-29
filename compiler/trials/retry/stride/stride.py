"""Prove a single protected, counted group of reads in a checked library."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"passing"))
import passing
from carry_calls import redirect
from ranges01 import binary, name, number, increment, need, Unknown


class Capture(passing.Compiler):
    def finish_function(self, k, params, ret, body, f):
        if k == self.focus:
            self.trace = f
        super().finish_function(k,params,ret,body,f)


def reads(expr, cursor):
    need(expr.op=="index")
    data,index = expr.args
    offset = 0
    sites = {id(index)}
    if index.op=="binary" and index.args[0]=="+":
        index, extra = binary(index, "+")
        sites.add(id(index))
        offset = number(extra)
    factor, variable = binary(index, "*")
    if variable.op=="literal":
        factor, variable = variable, factor
    k = number(factor)
    need(name(variable)==cursor and 0<=offset<k<=65535)
    return (name(data), k), sites


def proof(c):
    _,params,result,body = c.fns[c.focus]
    need(len(body)==4 and result in c.records and result not in c.entities)
    need(set(c.records[result].values())<=passing.SCALAR)
    need(set(params.values())=={"usize","&Array<usize>"})
    init,start,loop,exit_ = body
    need(init.op==start.op=="var" and loop.op=="while" and exit_.op=="return")
    state,_,initializer = init.args
    cursor,_,zero = start.args
    need(number(zero)==0 and name(exit_.args[0])==state)
    need(initializer.op=="call" and name(initializer.args[0]) in c.fns)
    need(all(params.get(name(a))=="usize" for a in initializer.args[1]))
    condition,steps,other = loop.args
    need(not other and 3<=len(steps)<=18)
    lhs,rhs = binary(condition,"<")
    count = name(rhs)
    need(name(lhs)==cursor and params.get(count)=="usize")
    increment(steps[-1],cursor)
    arith = {id(steps[-1].args[1])}
    indices, layouts, arguments = set(), set(), []
    for line in steps[:-2]:
        need(line.op=="let")
        var,_,value = line.args
        key,sites = reads(value,cursor)
        indices.add(id(value))
        layouts.add(key)
        arith.update(sites)
        arguments.append(var)
    need(len(layouts)==1)
    data,k = layouts.pop()
    need(params.get(data)=="&Array<usize>")
    names = [*params, state, cursor, *arguments]
    need(len(set(names))==len(names))
    update = steps[-2]
    need(update.op=="assign" and name(update.args[0])==state)
    call = update.args[1]
    need(call.op=="call")
    step = name(call.args[0])
    need(step in c.fns and [name(a) for a in call.args[1]]==[state,*arguments])
    need(c.fns[step][2]==result and list(c.fns[step][1].values())==[result,*(["usize"]*len(arguments))])
    return data,count,k,step,indices,arith


def specialize(c, code, mode, plain):
    owner = c.focus
    data,count,k,step,indices,arith = proof(c)
    f = c.trace
    need(not c.info[owner]["unknown_effects"] and not c.info[owner].get("range_guards"))
    need(set(f.index_sites.values()) == indices and set(f.arithmetic_sites.values()) == arith)
    need(len(f.index_sites)==len(indices) and len(f.arithmetic_sites)==len(arith))
    sites = set(f.index_sites) | set(f.arithmetic_sites)
    need(set(f.fast)==sites)
    original = c.done[owner]
    signature = original.splitlines()[0]
    need(original==signature+"\n"+"\n".join(f.lines)+"\n}\n")
    body = original
    if mode=="carry":
        body = passing.lower_owner(c,owner,step,passing.owner_args(c,owner,step))
    elif mode=="targeted":
        body = redirect(original,{step})
    need(code.count(body)==1 and "stride_slow_" not in code)
    slow_body = original if plain else body
    slow = "static "+slow_body.replace(" fn_"+owner+"(", " stride_slow_"+owner+"(",1)
    fast = body
    for i in sorted(sites):
        old = "\n"+f.lines[i]+"\n"
        need(fast.count(old)==1)
        fast = fast.replace(old,"\n"+f.fast[i]+"\n")
    arguments = ", ".join("v_"+arg for arg in c.fns[owner][1])
    check = (f"if (v_{count} != 0 && v_{count} > v_{data}->len / {k}) "
             f"return stride_slow_{owner}({arguments});")
    fast = fast.replace(signature,signature+"\n"+check,1)
    return code.replace(body,slow+fast), dict(data=data,count=count,stride=k,
                                              index=len(indices),arithmetic=len(arith))


def emit(text, owner, mode, guard=True, *, plain=False):
    assert mode in ("stock","carry","targeted")
    c = Capture(text, opt_ranges=True)
    c.focus = owner
    code = c.build(library=True)
    if owner not in c.done:
        return code,{}
    if mode!="stock":
        apply = passing.choose if mode=="carry" else passing.targeted
        code,plan = apply(c,code,owner)
        if not plan:
            return code,{}
    if guard:
        try:
            return specialize(c,code,mode,plain)
        except (Unknown, passing.Skip):
            pass
    return code,{}
