"""Collect the inliner's account for the exact objects with isolated fallbacks."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from isolate import ARMS, install
from plain import HERE, NAME, augmented, p, refs

FLAGS = {"gcc":["-fopt-info-inline-optimized-missed"],
         "clang":["-Rpass=inline","-Rpass-missed=inline"]}


def gcc(lines):
    pattern = r"(\w+(?:\.part\.\d+)?/\d+)"
    optimized = re.compile(r"optimized:\s+Inlined "+pattern+" into "+pattern)
    missed = re.compile(pattern+r"\s*->\s*"+pattern)
    keep, choices = [], []
    for line in lines:
        hit = optimized.search(line)
        if hit:
            inner,outer = hit.groups()
        else:
            skip = missed.search(line)
            if not skip:
                continue
            outer,inner = skip.groups()
        a,b = (x.partition("/")[0] for x in (outer,inner))
        if (a,b) in [("fn_batch","slot_apply_event"),("stride_slow_batch","slot_apply_event"),
                     ("slot_apply_event","slot_dispatch"),("slot_dispatch","slot_dispatch.part.0")]:
            keep.append(line)
            if hit:
                choices.append((outer,inner))
    def inside(target,callee):
        return [v for k,v in choices if k in target and v.partition("/")[0]==callee]
    roots = {k for k,_ in choices if k.startswith("fn_batch/")}
    app = inside(roots,"slot_apply_event")
    dispatch = inside(app,"slot_dispatch")
    fragment = inside(dispatch,"slot_dispatch.part.0")
    assert len(roots)==len(app)==1 and len(dispatch)==2
    return keep,dict(apply=app,dispatch=dispatch,fragment=fragment)


def clang(lines):
    keep, decisions = [], []
    for line in lines:
        hit = re.search(r"remark: '(slot_apply_event|slot_dispatch)' (not )?inlined into "
                        r"'(fn_batch|slot_apply_event|stride_slow_batch)' .*?"
                        r"\(cost=(-?\d+), threshold=(\d+)\)",line)
        if hit:
            keep.append(line)
            if hit[3]=="fn_batch" and hit[1]=="slot_dispatch":
                decisions.append((not hit[2],int(hit[4]),int(hit[5])))
    (accepted,cost,threshold), = decisions
    return keep,dict(inlined=accepted,cost=cost,threshold=threshold)


def measure(root):
    data = augmented()
    log = HERE/"isolated"/"objects.jsonl"
    seen = set()
    for name in ARMS:
        with install(name,data) as selected:
            known = refs(HERE/"isolated"/name/"checks",selected)
        for obj in map(json.loads,log.read_text().splitlines()):
            if obj["name"]!=name:
                continue
            cc,b = obj["cc"],obj["block"]
            ref = known["batch",cc,b,NAME]
            src = selected[b,NAME].encode()
            assert p.speed.digest(src)==ref["source"]
            (root/"solution.c").write_bytes(src)
            cmd = [cc,*p.build_cost.FLAGS,*FLAGS[cc],"-c","solution.c","-o","solution.o"]
            proc = sp.run(cmd,cwd=root,capture_output=True,check=True,timeout=120,
                          env=dict(os.environ,LC_ALL="C"))
            assert not proc.stdout and proc.stderr
            digest = p.speed.digest((root/"solution.o").read_bytes())
            assert obj["object"]==digest==ref["object"]
            text = proc.stderr.decode().splitlines()
            lines,result = (gcc if cc=="gcc" else clang)(text)
            symbol = "slot_dispatch.part.0" if cc=="gcc" else "slot_dispatch"
            calls = obj["calls"].get(symbol,0)
            assert calls==(2-len(result["fragment"]) if cc=="gcc" else int(not result["inlined"]))
            assert (name,cc,b) not in seen
            seen.add((name,cc,b))
            yield dict(cc=cc,block=b,name=name,object=digest,calls=calls,lines=lines,result=result)
    assert len(seen)==24


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with TemporaryDirectory() as work:
        for record in measure(Path(work)):
            print(json.dumps(record,sort_keys=True),flush=True)
