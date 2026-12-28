"""Price of the recognition gate and the larger compilation unit, not of running it."""
import argparse
from collections import defaultdict
import gc
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns, thread_time_ns

import compare
import ir01
import native
import runtime
from cases import TASKS, digest, save

VARIANTS = ("base","value")
KINDS = ("original","padded","wrong","expr","power")
SEEDS = (201773,201774)
COPIES = 8
OBJECT = ["-c","work.c","-o","work.o"]


def modules():
    for task,original in compare.sources().items():
        number = "524288" if task=="S" else "262144"
        yield task,"original",original
        yield task,"padded",compare.padded(original)
        yield task,"wrong",original.replace(number,"65536",1)
        yield task,"expr",original.replace(number,"("+number+" + 0)",1)
        yield task,"power",original.replace(number,"3",4)


def emit(src):
    compiler,_ = ir01.optimize(src,compact=True,library=True,digits=True)
    return compiler.build(True),compiler.trace["work"]["digits"]


def prepare():
    by_source, manifest = {},[]
    for task,kind,source in modules():
        for variant in VARIANTS:
            with compare.compiler(variant):
                code,decision = emit(source)
            expected = (kind=="original" or kind=="padded" and variant=="value")
            assert decision["applied"]==expected
            if not expected:
                assert decision["reason"]==("power of two" if kind=="power" else "same radix")
            if variant=="value":
                old = by_source[task,"original" if kind=="padded" else kind,"base"]
                assert old[1:]==(code,decision)
            by_source[task,kind,variant] = source,code,decision
            manifest.append(dict(task=task,kind=kind,variant=variant,source=digest(source),
                                 code=digest(code),size=len(code.encode()),decision=decision))
    return by_source,manifest


def schedule(seed):
    assert seed in SEEDS
    rng = Random(seed)
    plans = []
    for phase in ("generate",*runtime.CC):
        rounds = 32 if phase=="generate" else 16
        for t in TASKS:
            for kind in KINDS if phase=="generate" else ("padded",):
                for app in VARIANTS:
                    side = [0,1]*(rounds//2)
                    rng.shuffle(side)
                    plans.append([dict(phase=phase,task=t,kind=kind,app=app,flip=f,round=i)
                                  for i,f in enumerate(side)])
    for i in range(32):
        rng.shuffle(plans)
        for group in plans:
            if i<len(group):
                yield group[i]


def generation(source,code,decision,variant):
    gc.collect()
    gc.disable()
    try:
        with compare.compiler(variant):
            wall,cpu = perf_counter_ns(),thread_time_ns()
            results = [emit(source) for _ in range(COPIES)]
            cpu,wall = thread_time_ns()-cpu,perf_counter_ns()-wall
        assert all(r==(code,decision) for r in results)
        return wall,cpu
    finally:
        gc.enable()


def obj(folder,cc):
    cpu = native.cpu_time()
    start = perf_counter_ns()
    sp.run([cc,*runtime.FLAGS,*OBJECT],cwd=folder,check=True)
    return perf_counter_ns()-start,native.cpu_time()-cpu


def metadata(seed,manifest):
    return dict(cpu=0,seed=seed,copies=COPIES,modules=manifest,flags=runtime.FLAGS,objects=OBJECT,
                bridges={t:digest(native.bridge(t)) for t in TASKS})


def collect(target,seed):
    os.sched_setaffinity(0,{0})
    sources, manifest = prepare()
    env = dict(**metadata(seed,manifest),machine=runtime.environment())
    rows,objects = [],{}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for cc in runtime.CC:
            for t in TASKS:
                for v in VARIANTS:
                    code = sources[t,"padded",v][1]
                    (folder/"work.c").write_text(code+native.bridge(t))
                    obj(folder,cc)
                    objects[cc,t,v] = digest((folder/"work.o").read_bytes())
        for plan in schedule(seed):
            phase,t,k,app,flip = [plan[s] for s in ("phase","task","kind","app","flip")]
            times = {}
            for side in (flip,1-flip):
                v = app if side else "base"
                source,code,decision = sources[t,k,v]
                if phase=="generate":
                    wall,cpu = generation(source,code,decision,v)
                else:
                    (folder/"work.c").write_text(code+native.bridge(t))
                    wall,cpu = obj(folder,phase)
                    assert objects[phase,t,v]==digest((folder/"work.o").read_bytes())
                times[f"ns{side}"] = wall
                times[f"cpu{side}"] = cpu
            rows.append(dict(**plan,ns0=times["ns0"],ns1=times["ns1"],
                             cpu0=times["cpu0"],cpu1=times["cpu1"]))
    target.mkdir()
    native.write(target/"pairs.csv",rows)
    env.update(objects_sha={":".join(k):v for k,v in objects.items()},
               pairs=digest((target/"pairs.csv").read_bytes()))
    save(target/"env.json",env)


def replay(target,seed):
    _,manifest = prepare()
    env = json.loads((target/"env.json").read_text())
    assert all(env[k]==v for k,v in metadata(seed,manifest).items())
    assert env["pairs"]==digest((target/"pairs.csv").read_bytes())
    grouped = defaultdict(list)
    for row,p in zip(native.read(target/"pairs.csv"),schedule(seed),strict=True):
        assert all(row[k]==str(v) for k,v in p.items())
        wall,other,cpu,child = (int(row[k]) for k in ("ns0","ns1","cpu0","cpu1"))
        assert min(wall,other,cpu,child)>0
        grouped[p["phase"],p["task"],p["kind"],p["app"]].append(
            (other/wall,child/cpu,p["flip"],wall,other))
    for (phase,t,k,app),pairs in grouped.items():
        assert len(pairs)==(32 if phase=="generate" else 16)
        assert sum(p[2] for p in pairs)==len(pairs)//2
    return env, grouped


def summary(archives):
    for (env,grouped),path,seed in zip(archives,("first","repeat"),runtime.SEEDS,strict=True):
        machine,builds,_ = runtime.replay(compare.ROOT/path,seed)
        assert env["machine"]==machine
        for (cc,t,v),row in builds.items():
            if v in VARIANTS:
                assert env["objects_sha"][":".join((cc,t,v))]==row["object_hash"]
        print("seed",env["seed"])
        print("phase task kind app ratio cpu AB BA base_ms app_ms")
        normal,controls = [], []
        for key,pairs in sorted(grouped.items()):
            phase,t,k,app = key
            ratio = median(p[0] for p in pairs)
            if app=="base":
                controls.append(ratio)
            elif phase=="generate" and k!="padded":
                normal.append(ratio)
            times = (median(p[i] for p in pairs)/1e6/(COPIES if phase=="generate" else 1)
                     for i in (3,4))
            stats = (ratio,median(p[1] for p in pairs),
                     *(median(p[0] for p in pairs if p[2]==side) for side in (0,1)),*times)
            print(*key,*(f"{v:.5f}" for v in stats))
        assert len(normal)==8 and len(controls)==14
        print("unchanged",median(normal),max(normal),"controls",min(controls),max(controls),
              "pass",median(normal)<=1.05 and max(normal)<=1.10)
    assert archives[0][0]["objects_sha"]==archives[1][0]["objects_sha"]


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--second",action="store_true")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new):
        p.error("keep assertions, use --second with --new")
    if args.new:
        if args.new.exists():
            p.error("need a fresh directory")
        collect(args.new,SEEDS[args.second])
        replay(args.new,SEEDS[args.second])
    else:
        summary([replay(compare.ROOT/name,seed)
                 for name,seed in zip(("cost1","cost2"),SEEDS,strict=True)])
