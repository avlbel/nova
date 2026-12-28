"""Private copies versus unchanged Nova and three scalar C references."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from lower import lower, HERE, MODES
sys.path.insert(0,str(HERE.parent/"divflow"))
import kernels
from kernels import native, foreign, digest, stamp, correct, name, FLAGS, DRIVER
from pairs import inputs, checks, samples, TASKS, CCS, ROUNDS, FAST

SEEDS = (201800,201801)
REFERENCES = ("c","scaled","d78")
VARIANTS = dict(zip(("nova","copy","flow","corr"),MODES,strict=True))
EXTERNAL = ("goose",*kernels.FOREIGN)
GROUPS = (("c","c"),("nova","nova"),("nova","copy"),("c","nova"),
          ("scaled","nova"),("d78","nova"),("flow","corr")) + tuple(
          (ref,candidate) for ref in ("nova","copy",*REFERENCES) for candidate in ("flow","corr"))


def builds():
    for cc in CCS:
        for t in TASKS:
            for m in (*REFERENCES,*VARIANTS,*(EXTERNAL if cc=="gcc" else ())):
                yield cc,t,m


def source(t,m):
    return correct(t) if m in VARIANTS else kernels.source(t,m)


def compile_one(folder,cc,t,m,san):
    if m not in VARIANTS:
        return kernels.build(None,folder,cc,t,m,san) | dict(emit_ns=0,objects_ns=0)
    folder.mkdir()
    flags = [cc,"-std=c11",*FLAGS]
    link = []
    if san:
        if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
        flags += ["-fsanitize=address,undefined","-fno-sanitize-recover=all"]
        link.append("-no-pie")
    def run(*args):
        sp.run([*flags,*args],cwd=folder,check=True)
    (folder/"driver.c").write_text(DRIVER)
    sources = source(t,m)
    generated = []
    objects = []
    emit_ns = objects_ns = 0
    cpu = native.cpu_time()
    start = perf_counter_ns()
    for i,program in enumerate(sources):
        sym = ("edge" if t=="E" else "run")+str(i)
        before = perf_counter_ns()
        body,plans = lower(program,VARIANTS[m])
        emit_ns += perf_counter_ns()-before
        assert [k for k,p in plans.items() if p["applied"]]==([] if m=="nova" else [sym])
        if m!="nova":
            assert plans[sym]["sites"]==3 and len(plans[sym]["helpers"])==2
        bridge = native.BRIDGE.replace("INDEX",str(i)).replace("CALL",sym)
        code = body+bridge
        generated.append(code)
        (folder/f"lib{i}.c").write_text(code)
        obj = f"lib{i}.o"
        before = perf_counter_ns()
        run("-c",f"lib{i}.c","-o",obj)
        objects_ns += perf_counter_ns()-before
        objects.append(obj)
    run("-c","driver.c","-o","driver.o")
    run(*link,"driver.o",*objects,"-o","app")
    elapsed = perf_counter_ns()-start
    cpu = native.cpu_time()-cpu
    exe = folder/"app"
    if san:
        symbols = sp.check_output(["nm","-u",folder/"lib0.o"])
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
    return dict(name=name(cc,t,m),cc=cc,task=t,mode=m,ns=elapsed,child_ns=cpu,
                size=exe.stat().st_size,source=stamp(sources),generated=stamp(generated),
                binary=digest(exe.read_bytes()),emit_ns=emit_ns,objects_ns=objects_ns)


def plan(seed):
    rng = Random(seed)
    cells = []
    for cc in CCS:
        for t in TASKS:
            for k,*_ in samples(seed):
                views = list(GROUPS)
                if cc=="gcc" and k in FAST:
                    views += [("c",m) for m in EXTERNAL]
                    views += [("goose",m) for m in ("flow","corr")]
                cells.extend((cc,t,k,l,r) for l,r in views)
    assert len(set(cells))==len(cells)
    orders = {}
    for c in cells:
        order = [0,1]*(ROUNDS//2)
        rng.shuffle(order)
        orders[c]=order
    for i in range(ROUNDS):
        rng.shuffle(cells)
        for j,c in enumerate(cells):
            yield dict(round=i,position=j,cc=c[0],task=c[1],key=c[2],left=c[3],right=c[4],
                       flip=orders[c][i])


def config(seed):
    return dict(cpu=0,flags=FLAGS,seed=seed,rounds=ROUNDS,driver=digest(DRIVER),
                bridge=digest(native.BRIDGE),helpers=json.loads(json.dumps(foreign.meta())),
                files={file:digest((HERE/file).read_bytes()) for file in (
                      "lower.py","../../compiler01.py","../../runtime01.h","../divflow/scale.h")})


def collect(folder,seed,san):
    os.sched_setaffinity(0,{0})
    packets = inputs(seed)
    tests = {t:list(checks(t,packets)) for t in TASKS}
    with TemporaryDirectory() as work:
        root = Path(work)
        rows,count = [],0
        if san:
            os.environ["ASAN_OPTIONS"]="detect_leaks=0"
        for cc,t,m in builds():
            if san and m in EXTERNAL and m not in ("cpp","goose"):
                continue
            path = root/name(cc,t,m)
            rows.append(compile_one(path,cc,t,m,san))
            for args in tests[t]:
                native.invoke(path/"app",*args,timed=False)
                count += 1
        print("checked",len(rows),"builds",count,"probes",flush=True)
        if san:
            return
        env = native.environment(0)
        env.update(config(seed))
        for tool in ("gcc","zig","blood"):
            env["versions"][tool]=sp.check_output(
                [tool,"version" if tool=="zig" else "--version"],text=True).splitlines()[0]
        folder.mkdir()
        native.write(folder/"builds.csv",rows)
        native.write(folder/"inputs.csv",[r for _,_,r in packets.values()])
        timings = []
        for event in plan(seed):
            t = event["task"]
            args = packets[t,event["key"]][:2]
            pair = [None,None]
            for i in (event["flip"],1-event["flip"]):
                exe = root/name(event["cc"],t,event[("left","right")[i]])/"app"
                pair[i] = native.invoke(exe,*args,timed=True)
            (a,p),(b,q)=pair
            timings.append(dict(**event,ns_left=a,ns_right=b,peak_left=p,peak_right=q))
        native.write(folder/"pairs.csv",timings)
        for key in ("builds","inputs","pairs"):
            env[key]=digest((folder/(key+".csv")).read_bytes())
        (folder/"env.json").write_text(json.dumps(env,indent=2)+"\n")
        print("pairs",len(timings),flush=True)


def replay(folder,seed):
    env=json.loads((folder/"env.json").read_text())
    assert all(env[k]==v for k,v in config(seed).items())
    for key in ("builds","inputs","pairs"):
        assert env[key]==digest((folder/(key+".csv")).read_bytes())
    packets=inputs(seed)
    expected=[{k:str(v) for k,v in r.items()} for _,_,r in packets.values()]
    assert native.read(folder/"inputs.csv")==expected
    for row,(cc,t,m) in zip(native.read(folder/"builds.csv"),builds(),strict=True):
        assert (row["name"],row["cc"],row["task"],row["mode"])==(name(cc,t,m),cc,t,m)
        assert row["source"]==stamp(source(t,m)) and len(bytes.fromhex(row["binary"]))==32
        assert min(int(row[k]) for k in ("ns","size","child_ns"))>0
        if m in VARIANTS:
            assert 0 < int(row["emit_ns"])+int(row["objects_ns"]) < int(row["ns"])
            sym = "edge" if t=="E" else "run"
            bodies = [lower(text,VARIANTS[m])[0]+native.BRIDGE.replace("INDEX",str(i)).replace(
                "CALL",sym+str(i)) for i,text in enumerate(source(t,m))]
            assert row["generated"]==stamp(bodies)
    groups=defaultdict(list)
    for event,row in zip(plan(seed),native.read(folder/"pairs.csv"),strict=True):
        assert all(row[k]==str(v) for k,v in event.items())
        key=tuple(row[k] for k in ("cc","task","key","left","right"))
        a,b,p,q=(int(row[k]) for k in ("ns_left","ns_right","peak_left","peak_right"))
        assert min(a,b,p,q)>0
        groups[key].append((b/a,event["flip"],p,q,a,b))
    assert all(len(g)==ROUNDS and sum(rec[1] for rec in g)==ROUNDS//2 for g in groups.values())
    return groups


def gate(groups):
    counts=defaultdict(list)
    for (cc,t,k,l,r),values in groups.items():
        def ratio(base):
            return median(v[0] for v in groups[cc,t,k,base,r])
        if l==r:
            counts[cc+"_"+r+"_same"].append(.95<=ratio(l)<=1.05)
        if l!="nova" or r not in ("flow","corr"):
            continue
        memory = max(v[3] for base in ("nova","copy",*REFERENCES)
                     for v in groups[cc,t,k,base,r]) <= 32768
        tag = cc+"_"+r
        if k.startswith("short"):
            counts[tag+"_short"].append(memory and ratio(l)<=1.10)
        else:
            best = max(map(ratio,REFERENCES))<=1.10
            counts[tag+"_C"].append(best)
            counts[tag+"_win"].append(ratio(l)<=.95)
            counts[tag+"_long"].append(memory and best and ratio(l)<=.95 and ratio("copy")<1)
    return {k:f"{sum(v)}/{len(v)}" for k,v in sorted(counts.items())}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--new",type=Path)
    parser.add_argument("--verify",type=Path)
    parser.add_argument("--second",action="store_true")
    parser.add_argument("--sanitize",action="store_true")
    args=parser.parse_args()
    if (not __debug__ or sum(map(bool,(args.new,args.verify,args.sanitize)))!=1
            or args.new and args.new.exists()):
        parser.error("keep assertions, use --new DIR, --verify DIR, or --sanitize")
    seed = SEEDS[args.second]
    if not args.verify:
        collect(args.new,seed,args.sanitize)
    if not args.sanitize:
        print(gate(replay(args.new or args.verify,seed)))
