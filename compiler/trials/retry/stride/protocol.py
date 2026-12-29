"""Single workload. Keep controls, native calls and planned pair order identical on replay."""
from argparse import ArgumentParser
from functools import lru_cache
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stride import emit
from run import study, speed, build_cost
from records import save_csv, table
import wallet_lab
from forge import CHECK_ENV, SAN

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"passing"/"external"))
from other import without_clock
from native_loop import vector

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent/"passing"
OLD = "stock", "carry", "targeted"
FAST = tuple(n+"_fast" for n in OLD)
ARMS = ("inplace","value",*OLD,*FAST)
CC = "gcc", "clang"
COMPILE = 29201, 29202
SEEDS = 29203, 29204
bench = speed.bench
COUNT = 24


def keys():
    return [("batch",cc,b,n) for cc in CC for b in range(6) for n in ARMS]


def schedule(seed):
    groups = []
    for t,cc,b,n in keys():
        for p in bench.PARTS:
            for a in ARMS[:1 if n in ARMS[:2] else 2]:
                groups.append((t,cc,b,p,a,n))
            if n in FAST:
                groups.append((t,cc,b,p,n.removesuffix("_fast"),n))
    rng = Random(seed)
    directions = {}
    for k in groups:
        directions[k] = ["AB","BA"]*(COUNT//2)
        rng.shuffle(directions[k])
    for i in range(COUNT):
        rng.shuffle(groups)
        for k in groups:
            yield seed,i,*k,directions[k][i]


def orders(seed):
    # Williams design. Balance positions and immediate predecessors within each block.
    rng = Random(seed)
    labels = list(ARMS[2:])
    rng.shuffle(labels)
    groups = [(t,cc,b) for t,cc,b,n in keys() if n=="stock"]
    for i in range(6):
        rng.shuffle(groups)
        for group,(t,cc,b) in enumerate(groups):
            offset = i+b+CC.index(cc)
            for position,k in enumerate((0,1,5,2,4,3)):
                yield seed,i,group,t,cc,b,labels[(offset+k)%6],position


def source(task, files, block, arm):
    assert task=="batch" and arm in ARMS
    if arm in ARMS[:2]:
        return speed.unit(task,files,block,arm)
    text = speed.module(task,files[block])
    mode = arm.removesuffix("_fast")
    code,plan = emit(text,task,mode,guard=arm in FAST)
    if arm in FAST:
        assert plan == dict(data="events",count="count",stride=2,index=2,arithmetic=4)
    else:
        assert not plan
    return code+"\n"+speed.wrapper(task, True),plan


@lru_cache(maxsize=1)
def texts():
    files = speed.inputs()
    return {(b,n):source("batch",files,b,n)[0] for b in range(6) for n in ARMS}


def known():
    result = {}
    for seed in (29183,29184):
        for row in table(PREVIOUS/"timings"/f"builds-{seed}.csv"):
            k = row["task"],row["cc"],int(row["block"]),row["name"]
            if k[0]=="batch" and k[-1] in ARMS:
                record = {key:row[key] for key in ("object","source","public","exports","text","sha")}
                assert result.setdefault(k,record)==record
    assert len(result)==60
    return result


def responses():
    expected = {}
    for line in (PREVIOUS/"verified.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,plan,replies = json.loads(line)
        if t=="batch":
            assert expected.setdefault(b,replies)==replies
    return expected


def compile_one(root,cc,n,raw,san=False):
    data = speed.build(root,cc,n,raw,san=san)
    obj = (root/"solution.o").read_bytes()
    if san:
        for unit in ("solution.o","driver.o"):
            required = sp.check_output(["nm","-u",unit],cwd=root)
            assert b"__asan_report_" in required and b"__ubsan_handle_" in required
    return dict(**data,object=speed.digest(obj))


def verify(vectors, folder):
    folder.mkdir()
    raw,expected,history = texts(),responses(),known()
    with (folder/"checked.jsonl").open("x") as out, TemporaryDirectory() as work:
        root = Path(work)
        for b in range(6):
            examples = [vector("batch",vectors,p,b) for p in ("probe","short","wide")]
            answers = [speed.digest(r) for _,r in examples]
            assert answers==expected[b]
            for cc in CC:
                flags = list(SAN)
                if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
                for n in ARMS:
                    key = "batch",cc,b,n
                    row = dict(task="batch",cc=cc,block=b,name=n,replies=answers)
                    for san in (False,True):
                        with patch.multiple(wallet_lab,expanded=without_clock,SAN=flags):
                            info = compile_one(root,cc,n,raw[b,n],san)
                        if not san:
                            for field in ("source","object","exports","public","text"):
                                row[field] = info[field]
                                if key in history:
                                    assert str(info[field]) == history[key][field]
                        for data,reply in examples:
                            p = sp.run([root/"exec"], input=data, capture_output=True, timeout=30,env=CHECK_ENV)
                            assert not p.returncode and not p.stderr, (key,p.returncode,p.stderr[:300])
                            assert p.stdout == (1).to_bytes(8,"little")+reply*bench.N
                    print(json.dumps(row,sort_keys=True),file=out,flush=True)
                print(bench.stamp(),cc,b,flush=True)
    reference(folder)


def reference(folder):
    expected,history = responses(),known()
    refs = {}
    for line in (folder/"checked.jsonl").read_text().splitlines():
        r = json.loads(line)
        key = t,cc,b,n = r["task"],r["cc"],r["block"],r["name"]
        assert key not in refs and r["replies"]==expected[b]
        assert r["public"]==(1 if n in ARMS[:2] else 26)
        assert r["text"]>0 and len(r["object"])==64
        assert r["exports"]==history[t,cc,b,"inplace" if n in ARMS[:2] else "stock"]["exports"]
        assert r["source"]==speed.digest(texts()[b,n].encode())
        if key in history:
            for f in ("object","source","public","exports","text"):
                assert str(r[f])==history[key][f]
        refs[key] = r
    assert set(refs)==set(keys())
    simulate = {b:speed.digest(build_cost.old.sim_expected(b)) for b in range(6)}
    previous = [json.loads(l) for l in (HERE/"simulate.jsonl").read_text().splitlines()]
    assert previous == [[cc,b,n,refs["batch",cc,b,n]["object"],simulate[b]]
                        for cc in CC for b in range(6) for n in FAST]
    return refs


def costs(folder, refs):
    with TemporaryDirectory() as work:
        for seed in COMPILE:
            rows = []
            for _,r,g,t,cc,b,n,p in orders(seed):
                obj,ns = build_cost.compile_object(Path(work),cc,texts()[b,n].encode(),timing=True)
                assert ns>0 and refs[t,cc,b,n]["object"]==obj
                rows.append(dict(seed=seed,round=r,group=g,task=t,cc=cc,block=b,
                                 name=n,position=p,ns=ns,object=obj))
            save_csv(folder/f"times-{seed}.csv",rows)
            print(bench.stamp(),seed,"complete",flush=True)


def runtime(folder, refs, vectors):
    history = known()
    files = speed.inputs()
    expected = {k:r["source"] for k,r in refs.items()}
    mapping = {(k[1],k[3],r["source"]):k for k,r in refs.items()}

    def compile_checked(root,cc,n,raw):
        data = compile_one(root,cc,n,raw)
        k = mapping[cc,n,data["source"]]
        for field in ("object","source","exports","public","text"):
            assert data[field]==refs[k][field]
        if k in history:
            assert data["sha"]==history[k]["sha"]
        return data

    with patch.multiple(bench, ARMS=ARMS, TASKS=("batch",), keys=keys, schedule=schedule,
                        check_sources=lambda:expected, source=source, build=compile_checked):
        with TemporaryDirectory() as work:
            fixtures = bench.fixture(vectors, Path(work))
            for seed in SEEDS:
                with TemporaryDirectory() as case:
                    bench.series(folder,files,fixtures,seed,Path(case))


def main():
    parser = ArgumentParser()
    parser.add_argument("checks",type=Path)
    opt = parser.add_mutually_exclusive_group()
    opt.add_argument("--check",type=Path,metavar="VECTORS")
    opt.add_argument("--cost",type=Path)
    opt.add_argument("--time",nargs=2,type=Path,metavar=("VECTORS","DEST"))
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.check:
        verify(args.check,args.checks)
        return
    refs = reference(args.checks)
    if not (args.cost or args.time):
        print(len(refs),"objects")
        return
    if os.sched_getaffinity(0)!={0}:
        parser.error("use taskset -c 0")
    folder = args.cost or args.time[1]
    folder.mkdir()
    meta = build_cost.environment()
    meta["start"] = bench.stamp()
    if args.cost:
        costs(folder,refs)
    else:
        runtime(folder,refs,args.time[0])
    meta["end"] = bench.stamp()
    (folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    with study():
        main()
