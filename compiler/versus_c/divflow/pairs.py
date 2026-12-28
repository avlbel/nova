"""Fresh directories only. Compare adjacent processes, one packet per invocation."""
import argparse
from array import array
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory

from kernels import (HERE, FLAGS, DRIVER, ORDINARY, GOOSE, FOREIGN, bench, native, foreign,
                     name, modes, source, stamp, build, digest)
from common import TASKS, checked_kit, ROOT as TRIAL
from variant import SCALE, EXPERIMENT

SEEDS = (201790,201791)
CCS = ("gcc","clang")
ROUNDS = 30
FAST = ("random", "sorted")
CONTROL = (("c","c"), ("c","d78"), ("c","scaled"), ("d78","scaled"),
           ("c","native"), ("native","scale"), ("c","scale"),
           ("scaled","scale"), ("d78","scale"))
MAX = (1<<64)-1


def matrix():
    for cc in CCS:
        for task in TASKS:
            for mode in modes(cc):
                yield cc,task,mode


def samples(seed):
    rng = Random(seed)
    xs = list(range(256))*16
    rng.shuffle(xs)
    wide = [rng.getrandbits(64) for _ in xs]
    yield "random",xs,130,16
    yield "sorted",sorted(xs),130,16
    for d in (127,128,130,65520):
        yield f"wide{d}",wide,d,16
    for n,reps in ((0,65536),(1,65536),(8,8192),(128,512),(1024,64)):
        yield f"short{n}",xs[:n],130,reps


def inputs(seed):
    data = {}
    for task in TASKS:
        for key,xs,d,reps in samples(seed):
            raw, result = native.packet(task,xs,len(xs),d-2,reps)
            desc = dict(task=task,key=key,n=len(xs),limit=d-2,reps=reps,raw=digest(raw),out=digest(result))
            data[task,key] = raw,result,desc
    return data


def checks(task, packets):
    words = [0,1,2,MAX,MAX-1,2**32-1,2**32,127,128,129,130,131,65518,65519,65520]
    for xs in ([],[MAX],[0,MAX],words):
        for m in sorted({0,1,len(xs),max(0,len(xs)-1),len(xs)+2}):
            for limit in (0,1,125,126,128,65518,65519,MAX):
                yield native.packet(task, xs, m, limit)
    for (family,_), (raw, expected, _) in packets.items():
        if family==task:
            buf = array("Q", raw)
            buf[3]=0
            yield buf.tobytes(), expected


def plan(seed):
    rng = Random(seed)
    cells = []
    flips = {}
    for cc in CCS:
        for task in TASKS:
            for key, *_ in samples(seed):
                pairs = list(CONTROL)
                if cc=="gcc":
                    pairs += [("c","goose"),("c","fallback"),("fallback","goose")]
                    if key in FAST:
                        pairs += [("c",m) for m in FOREIGN]
                for left,right in pairs:
                    cell = cc,task,key,left,right
                    cells.append(cell)
                    order = [0,1]*(ROUNDS//2)
                    rng.shuffle(order)
                    flips[cell]=order
    assert len(set(cells))==len(cells)
    for i in range(ROUNDS):
        rng.shuffle(cells)
        for j,c in enumerate(cells):
            cc,task,key,left,right=c
            yield dict(round=i,position=j,cc=cc,task=task,key=key,left=left,right=right,
                       flip=flips[c][i])


def settings(seed):
    return dict(seed=seed,cpu=0,flags=FLAGS,fallback=["-U__SIZEOF_INT128__"],
                change=digest(EXPERIMENT),rounds=ROUNDS,driver=digest(DRIVER),
                bridge=digest(native.BRIDGE),scale=digest(SCALE),
                adapters=json.loads(json.dumps(foreign.meta())),
                kit=json.loads((TRIAL/"sealed.json").read_text())["kit"])


def collect(kit,folder,seed,san=False):
    checked_kit(kit)
    os.sched_setaffinity(0,{0})
    packets = inputs(seed)
    probes = {t:list(checks(t,packets)) for t in TASKS}
    if san:
        os.environ["ASAN_OPTIONS"]="detect_leaks=0"
    with TemporaryDirectory() as work:
        root = Path(work)
        binaries = {}
        count = 0
        for cc,t,m in matrix():
            if san and m in FOREIGN and m!="cpp":
                continue
            path = root/name(cc,t,m)
            row = build(kit,path,cc,t,m,san)
            binaries[cc,t,m] = row
            for raw,result in probes[t]:
                native.invoke(path/"app",raw,result,timed=False)
                count += 1
        for t in TASKS:
            assert binaries["gcc",t,"goose"]["generated"]==binaries["gcc",t,"fallback"]["generated"]
        print("checked",len(binaries),"builds",count,"probes",flush=True)
        if san:
            return
        env = native.environment(0)
        env.update(settings(seed))
        for tool in ("gcc","blood","zig"):
            env["versions"][tool] = sp.check_output(
                [tool,"version" if tool=="zig" else "--version"],text=True).splitlines()[0]
        folder.mkdir()
        native.write(folder/"builds.csv",list(binaries.values()))
        native.write(folder/"inputs.csv",[r for _,_,r in packets.values()])
        timings = []
        for row in plan(seed):
            cc,t = row["cc"],row["task"]
            raw,expected,_ = packets[t,row["key"]]
            for arm in (("right","left") if row["flip"] else ("left","right")):
                app = root/name(cc,t,row[arm])/"app"
                row["ns_"+arm],row["peak_"+arm]=native.invoke(app,raw,expected,timed=True)
            timings.append({k:row[k] for k in ("round","position","cc","task","key","left","right",
                                               "flip","ns_left","ns_right","peak_left","peak_right")})
        native.write(folder/"pairs.csv",timings)
        for stem in ("builds","inputs","pairs"):
            env[stem]=digest((folder/(stem+".csv")).read_bytes())
        (folder/"env.json").write_text(json.dumps(env,indent=2)+"\n")
        print("recorded",len(timings),"pairs",flush=True)


def replay(folder,seed):
    env=json.loads((folder/"env.json").read_text())
    assert all(env[k]==v for k,v in settings(seed).items())
    for stem in ("builds","inputs","pairs"):
        assert env[stem]==digest((folder/(stem+".csv")).read_bytes())
    packets = inputs(seed)
    assert native.read(folder/"inputs.csv")==[{k:str(v) for k,v in r.items()} for _,_,r in packets.values()]
    builds = native.read(folder/"builds.csv")
    work = {}
    for row,(cc,t,m) in zip(builds,matrix(),strict=True):
        assert (row["name"],row["cc"],row["task"],row["mode"])==(name(cc,t,m),cc,t,m)
        assert row["source"]==stamp(source(t,m)) and len(bytes.fromhex(row["binary"]))==32
        assert min(int(row[k]) for k in ("size","ns","child_ns"))>0
        if m not in FOREIGN:
            assert len(bytes.fromhex(row["generated"]))==32
        if m in GOOSE:
            assert work.setdefault(t,row["generated"])==row["generated"]
    groups = {}
    for event,row in zip(plan(seed),native.read(folder/"pairs.csv"),strict=True):
        assert all(row[k]==str(v) for k,v in event.items())
        cell=tuple(row[k] for k in ("cc","task","key","left","right"))
        a,b,p,q=(int(row[k]) for k in ("ns_left","ns_right","peak_left","peak_right"))
        assert min(a,b,p,q)>0
        groups.setdefault(cell,[]).append((b/a,q,int(row["flip"]),a,b,p))
    assert all(len(g)==ROUNDS and sum(rec[2] for rec in g)==ROUNDS//2 for g in groups.values())
    return groups


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--kit",type=Path)
    parser.add_argument("--new",type=Path)
    parser.add_argument("--second",action="store_true")
    parser.add_argument("--sanitize",action="store_true")
    parser.add_argument("--verify",type=Path)
    args=parser.parse_args()
    if (not __debug__ or sum(map(bool,(args.new,args.sanitize,args.verify)))!=1
            or bool(args.kit)!=bool(args.new or args.sanitize) or args.new and args.new.exists()):
        parser.error("keep assertions, compare a fresh run or use --verify DIR")
    seed = SEEDS[args.second]
    if args.kit:
        collect(args.kit.resolve(),args.new,seed,args.sanitize)
    if not args.sanitize:
        print("groups",len(replay(args.new or args.verify,seed)))
