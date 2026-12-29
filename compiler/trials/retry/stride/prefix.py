"""Copy only the root and a unique non-leaf child in the fallback of a proved loop."""
from collections import Counter
from copy import copy
from functools import lru_cache
import re

from private import PRIVATE, isolate, edges, emit, p, passing

need = passing.require


def names(known,root):
    group = {root}
    for key in reversed(known):
        if key in group:
            group.update(known[key].children)
    branch = {k for k in known[root].children if known[k].children}
    need(len(branch)<=1)
    return group,branch|{root}


def definitions(c,root,graph,selected,budget,words):
    local = copy(c)
    local.slots = {}
    base,extra = {},{}
    prices = []
    for key in graph:
        proc = passing.Private(local,key)
        definition = proc.definition(force=False)
        local.slots[key] = proc.record, proc.update
        count = proc.saves*len(c.records[proc.record])+proc.fields
        cost = definition.count("\n")
        copies = 1+int(key in selected)
        budget -= cost*copies
        words -= count*copies
        need(budget>=0 and words>=0)
        prices.append((key,cost,count,copies))
        need(proc.record==c.fns[root][2] and definition.endswith("}\n"))
        calls = PRIVATE.findall(definition)
        need(calls and calls[0]=="slot_"+key)
        need(Counter(calls[1:])==Counter("slot_"+k for k in graph[key].children))
        need(re.findall(r"\bslot_\w+",definition)==calls)
        need(not any('"' in line and "slot_" in line for line in definition.splitlines()))
        base[key] = definition
        if key in selected:
            extra[key] = rename(definition,selected)
    plan = dict(selected=list(extra),lines=sum(n*m for _,n,_,m in prices),
                words=sum(w*m for _,_,w,m in prices),costs=prices)
    return "".join(base.values()), "".join(extra.values()), plan


def rename(text,selected):
    def sub(match):
        if match[1][len("slot_"):] in selected:
            return "cold_"+match[0]
        return match[0]
    return PRIVATE.sub(sub,text)


def duplicate(text,owner,*,budget=32768,words=2048):
    c = passing.Compiler(text,opt_ranges=True)
    stock = c.build(library=True)
    carry,plan = passing.choose(c,stock,owner,budget=budget,snapshot_words=words)
    if not plan:
        return None
    try:
        (root,stats), = plan[owner].items()
        known = passing.closed(c,8192,16)
        group,selected = names(known,root)
        graph = {k:v for k,v in known.items() if k in group}
        base,extra,meta = definitions(c,root,graph,selected,budget,words)
        need(stats["lines"]==base.count("\n") and stats["definitions"]==len(graph))
        lead = stock.removesuffix("".join(c.done.values()))
        need(carry.startswith(lead+base))
        guarded,proof = emit(text,owner,"carry")
        need(bool(proof) and guarded.startswith(lead+base) and "cold_slot_" not in guarded)
        need(isolate.ATTRIBUTE not in guarded)
        # Reconstruct the fallback from the same closed owner and check the whole unit.
        signature = c.done[owner].splitlines()[0]
        need(signature.startswith("S_") and " fn_"+owner+"(" in signature)
        original = passing.lower_owner(c,owner,root,passing.owner_args(c,owner,root))
        slow = "static "+original.replace(" fn_"+owner+"("," stride_slow_"+owner+"(",1)
        need(carry.count(original)==1 and guarded.count(slow+signature)==1)
        start = guarded.index(slow)
        end = start+len(slow)
        need(guarded[:start]==carry[:carry.index(original)])
        need(PRIVATE.findall(slow)==["slot_"+root])
        need(PRIVATE.findall(guarded[end:])==["slot_"+root])
        renamed = rename(slow,selected)
        need(renamed.replace("cold_slot_","slot_")==slow)
        content = extra+isolate.ATTRIBUTE+renamed
        new = guarded[:start]+content+guarded[end:]
        need(new.replace(content,slow,1)==guarded)
        return guarded,new,meta
    except passing.Skip:
        return None


@lru_cache(maxsize=1)
def variants():
    entries = {}
    files = p.speed.inputs()
    for b in range(6):
        raw,new,meta = duplicate(p.speed.module("batch",files[b]),"batch")
        wrapper = "\n"+p.speed.wrapper("batch",True)
        entries["batch",raw+wrapper] = new+wrapper,meta
    for layout in edges.LAYOUTS:
        raw,new,meta = duplicate(edges.program(*layout),"scan")
        entries["scan",raw] = new,meta
    assert len(entries)==9
    return entries


def apply(raw,owner):
    return variants()[owner,raw][0]
