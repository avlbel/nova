"""Inspect the two object versions after changing only the slow-path C source."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from plain import HERE, NAME, augmented, p, refs
import trace as tr


def collect(root, raw, known, cc, b, name, *, detail=False):
    data = raw[b,name].encode()
    obj, _ = p.build_cost.compile_object(root,cc,data)
    record = known["batch",cc,b,name]
    assert obj==record["object"] and p.speed.digest(data)==record["source"]

    def read(*args):
        return sp.check_output(["objdump",*args,root/"solution.o"],text=True,
                               env=dict(os.environ,LC_ALL="C"))

    sizes, labels, names = tr.sections(read("-t"))
    groups = tr.instructions(read("-drw","--no-show-raw-insn"),sizes)

    def sites(label):
        key = names[label]
        for offset,op,args in groups[key]:
            if op in tr.CALL | tr.JUMP:
                dst = tr.target(op,args,key,sizes,labels,names)
                if dst:
                    yield offset,op,dst

    adapter = list(sites("trial"))
    assert any(destination=="fn_batch" for _,_,destination in adapter)
    owner = names["fn_batch"]
    prefix = []
    for _,op,args in groups[owner]:
        if op.startswith("j") or op in tr.CALL or op.startswith("ret"):
            break
        prefix.append(op+" "+args.strip())
    assert prefix
    edges = list(sites("fn_batch"))
    calls = Counter(label for _,op,label in edges if op in tr.CALL)
    result = dict(block=b,cc=cc,name=name,object=obj,adapter=adapter,
                owner_bytes=sizes[owner],entry=prefix,edges=edges,calls=calls,
                separate_slow=[(label,sizes[names[label]]) for label in sorted(names)
                               if label.startswith("stride_slow_")])
    if detail:
        ops = [op for _,op,_ in groups[owner]]
        result.update(mnemonics=p.speed.digest(" ".join(ops).encode()),
                      instructions=len(ops),text=record["text"])
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    raw = augmented()
    known = refs(HERE/"plain-checks",raw)
    with TemporaryDirectory() as work:
        for cc in p.CC:
            for b in range(6):
                for n in ("carry_fast",NAME):
                    result = collect(Path(work),raw,known,cc,b,n)
                    print(json.dumps(result,sort_keys=True),flush=True)
