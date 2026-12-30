"""Build, validate, and time the two Wallet loops with one common exit."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

from join import emit
import protocol as p
from protocol import bench, save_csv, table
import edge
import trace as tr

tasks = "batch", "generate"
CC = "gcc", "clang"
ARMS = "inplace", "value", "stock", "base", "join", "targeted"
COMPILE = 29211,29212
SEEDS = 29213,29214
TRACK = "base","join"
DIRECT = ("base",)
CANDIDATE = "join"
COUNT = 24
FIELDS = "object source public exports text".split()


def keys():
    return [(t,cc,b,n) for t in tasks for cc in CC for b in range(6) for n in ARMS]


def schedule(seed):
    groups = []
    rng = Random(seed)
    for t,cc,b,n in keys():
        for part in bench.PARTS:
            for a in ARMS[:1 if n in ARMS[:2] else 2]:
                groups.append((t,cc,b,part,a,n))
            if n==CANDIDATE:
                for a in DIRECT:
                    groups.append((t,cc,b,part,a,n))
    directions = {}
    for k in groups:
        directions[k] = ["AB","BA"]*(COUNT//2)
        rng.shuffle(directions[k])
    for i in range(COUNT):
        rng.shuffle(groups)
        for k in groups:
            yield seed,i,*k,directions[k][i]


def orders(seed):
    rng = Random(seed)
    names = list(ARMS[2:])
    rng.shuffle(names)
    groups = [(t,cc,b) for t,cc,b,n in keys() if n=="stock"]
    for i in range(4):
        rng.shuffle(groups)
        for g,(t,cc,b) in enumerate(groups):
            off = i+CC.index(cc)+b+tasks.index(t)
            for pos,j in enumerate((0,1,3,2)):
                yield seed,i,g,t,cc,b,names[(off+j)%4],pos


def source(t,files,b,n):
    if n not in ("base","join"):
        return p.speed.unit(t,files,b,n)
    unit = p.speed.module(t,files[b])
    code,plan = emit(unit,t,guard=t=="batch",fold=n=="join")
    if n=="join":
        assert plan==dict(root="apply_event",target="dispatch",sites=2,
                          lines=622,fields=1,copies=0)
    else:
        assert not plan
    return code+"\n"+p.speed.wrapper(t,True),plan


@lru_cache(maxsize=1)
def texts():
    files = p.speed.inputs()
    return {(t,b,n):source(t,files,b,n)[0] for t in tasks for b in range(6) for n in ARMS}


def prior():
    result,count = {},Counter()
    for folder,seeds in [(p.PREVIOUS/"timings",(29183,29184)),(p.HERE/"plain-time",(29207,29208))]:
        for seed in seeds:
            seen = set()
            for row in table(folder/f"builds-{seed}.csv"):
                name,t = row["name"],row["task"]
                if name==("carry_plain" if t=="batch" else "carry"):
                    name = "base"
                if name not in ARMS or name=="join":
                    continue
                k = t,row["cc"],int(row["block"]),name
                assert k not in seen
                seen.add(k)
                record = {key:row[key] for key in (*FIELDS,"sha","bytes")}
                assert result.setdefault(k,record)==record
                count[k] += 1
    assert set(result)=={k for k in keys() if k[-1]!="join"}
    assert all(v in (2,4) for v in count.values())
    return result


def responses():
    expected = {}
    for line in (p.PREVIOUS/"verified.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,plan,replies = json.loads(line)
        assert expected.setdefault((t,b),replies)==replies
    return expected


def sites(root,t):
    def read(*args):
        return sp.check_output(["objdump",*args,root/"solution.o"],text=True,
                               env=dict(os.environ,LC_ALL="C"))
    sizes, labels, names = tr.sections(read("-t"))
    groups = tr.instructions(read("-drw","--no-show-raw-insn"),sizes)
    key = names["fn_"+t]
    calls = Counter()
    for offset,op,args in groups[key]:
        if op in tr.CALL | tr.JUMP:
            dst = tr.target(op,args,key,sizes,labels,names)
            if dst:
                calls[op+" "+dst] += 1
    return dict(edges=calls,owner_bytes=sizes[key])


def run(root,examples):
    for data,reply in examples:
        proc = sp.run([root/"exec"],input=data,capture_output=True,timeout=30,env=p.CHECK_ENV)
        assert not proc.returncode and not proc.stderr, (proc.returncode,proc.stderr[:300])
        assert proc.stdout==(1).to_bytes(8,"little")+reply*bench.N

def verify_one(item):
    vectors,folder,t,cc = item
    expected,raw,old = responses(),texts(),p.build_cost.old
    flags = list(p.SAN)
    if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
    with TemporaryDirectory() as work,(folder/f"{t}-{cc}.jsonl").open("x") as out:
        root = Path(work)
        old.caller(root,cc)
        for b in range(6):
            examples = [p.vector(t,vectors,part,b) for part in ("probe","short","wide")]
            replies = [p.speed.digest(reply) for _,reply in examples]
            assert replies==expected[t,b]
            for n in ARMS:
                row = dict(task=t,cc=cc,block=b,name=n,replies=replies)
                for san in (False,True):
                    with patch.multiple(p.wallet_lab,expanded=p.without_clock,SAN=flags):
                        info = p.compile_one(root,cc,n,raw[t,b,n],san)
                    if not san:
                        for f in FIELDS:
                            row[f] = info[f]
                        if n in ARMS[2:]:
                            old.tool(root,cc,"simulate.o","solution.o","-o","simulate","-lm","-ldl","-pthread")
                            sim = old.tool(root,"./simulate")
                            assert sim==old.sim_expected(b)
                            row["simulate"] = p.speed.digest(sim)
                        if n in TRACK:
                            row.update(sites(root,t))
                    run(root,examples)
                print(json.dumps(row,sort_keys=True),file=out,flush=True)
            print(bench.stamp(),t,cc,b,flush=True)
        if t=="batch":
            for san in (False,True):
                control = edge.run(root,raw[t,0,"stock"],cc,san)
                for n in TRACK:
                    assert edge.run(root,raw[t,0,n],cc,san)==control
                print(cc,san,*control[1:3],flush=True)


def reference(folder):
    expected,history,raw = responses(),prior(),texts()
    refs = {}
    simulate = {b:p.speed.digest(p.build_cost.old.sim_expected(b)) for b in range(6)}
    for t in tasks:
        for cc in CC:
            for line in (folder/f"{t}-{cc}.jsonl").read_text().splitlines():
                r = json.loads(line)
                b,n = r["block"],r["name"]
                k = t,cc,b,n
                assert r["task"]==t and r["cc"]==cc and k not in refs
                assert r["replies"]==expected[t,b]
                assert r["text"]>0 and len(r["object"])==64
                assert r["source"]==p.speed.digest(raw[t,b,n].encode())
                c = n in ARMS[:2]
                assert r["public"]==(1 if c else 26)
                assert r["exports"]==history[t,cc,b,"inplace" if c else "stock"]["exports"]
                if not c:
                    assert r["simulate"]==simulate[b]
                if n in TRACK:
                    assert r["owner_bytes"]>0 and all(v>0 for v in r["edges"].values())
                if k in history:
                    for f in FIELDS:
                        assert str(r[f])==history[k][f], (k,f)
                refs[k] = r
    assert set(refs)==set(keys())
    return refs


def costs(folder,refs):
    raw = texts()
    with TemporaryDirectory() as work:
        for seed in COMPILE:
            rows = []
            for _,r,g,t,cc,b,n,pos in orders(seed):
                obj,ns = p.build_cost.compile_object(Path(work),cc,raw[t,b,n].encode(),timing=True)
                assert ns>0 and refs[t,cc,b,n]["object"]==obj
                rows.append(dict(seed=seed,round=r,group=g,task=t,cc=cc,block=b,
                                 name=n,position=pos,ns=ns,object=obj))
            save_csv(folder/f"times-{seed}.csv",rows)
            print(bench.stamp(),seed,"complete",flush=True)


def runtime(folder,refs,vectors):
    # protocol.runtime selects batch by default. Both loops need their own fixtures.
    original = bench.fixture

    def fixtures(*args):
        with patch.object(bench,"TASKS",tasks):
            return original(*args)

    with patch.multiple(p,known=prior,keys=keys,schedule=schedule,ARMS=ARMS,
                        source=source,SEEDS=SEEDS), patch.object(bench,"fixture",fixtures):
        p.runtime(folder,refs,vectors)


def main(*, worker=verify_one):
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
        args.checks.mkdir()
        with ProcessPoolExecutor(max_workers=4) as pool:
            list(pool.map(worker,[(args.check,args.checks,t,cc) for t in tasks for cc in CC]))
    refs = reference(args.checks)
    different = sum(r["object"]!=refs[t,cc,b,DIRECT[0]]["object"]
                    for (t,cc,b,n),r in refs.items() if n==CANDIDATE)
    print(len(refs),"objects,",different,"changed",flush=True)
    if not (args.cost or args.time):
        return
    assert different
    if os.sched_getaffinity(0)!={0}:
        parser.error("use taskset -c 0")
    folder = args.cost or args.time[1]
    folder.mkdir()
    meta = p.build_cost.environment()
    meta["start"] = bench.stamp()
    if args.cost:
        costs(folder,refs)
    else:
        runtime(folder,refs,args.time[0])
    meta["end"] = bench.stamp()
    (folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    main()
