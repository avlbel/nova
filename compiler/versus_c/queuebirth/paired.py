"""Fresh directories only. Same three-argument queue ABI as divwidth."""
from argparse import ArgumentParser
import csv
from functools import lru_cache
import json
import os
from pathlib import Path
from random import Random
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
DIV = (HERE.parent/"divwidth").resolve()
sys.path.insert(0,str(DIV))
sys.path.insert(1,str(HERE.parents[1]))
from build import FLAGS, CCS, FOREIGN, environment, assemble, stamp, digest
from inputs import ROOT, PROGRAMS, cases, expected
from measure import COLUMNS, ROUNDS
from extend import emit, MODES

SEEDS = (28195, 28196)
TASKS = {"bind1":"queue/entity/access/bind1.nova", "bind2":"queue/entity/access/bind2.nova",
         "trial1":"queue/entity/trial1/queue.nova", "trial2":"queue/entity/trial2/queue.nova"}
NOVA = (*MODES,"array","pool")
LARGE = [(500000,32),(500000,4096),(125000,16384),(125000,65536),(125000,65537)]
COMMON = [(n,w) for n in (4096,65536) for w in (7,130,1021)]
SHORT = [(n,w) for n in (0,8) for w in (7,130,4096)]
GRID = LARGE + COMMON + SHORT


def targets():
    for cc in CCS:
        for mode in ("c",*NOVA,*(FOREIGN if cc=="gcc" else ())):
            yield cc, mode


def cells():
    for cc in CCS:
        for n,w in GRID:
            pairs = [("c","c"), ("local","local")]
            pairs += [("c",m) for m in NOVA]
            pairs += [("local",m) for m in NOVA if m!="local"]
            if (n,w) in LARGE:
                extra = ("regular","birth","packed","pool","array")
                pairs += [(a,b) for i,a in enumerate(extra) for b in extra[i+1:]]
            if (n,w) in COMMON and cc=="gcc":
                pairs += [("c",m) for m in FOREIGN]+[("single","single")]
            for a,b in pairs:
                yield cc,n,w,a,b


def plan(seed):
    rng = Random(seed)
    keys = list(cells())
    assert len(keys)==len(set(keys))
    flips = {}
    for key in keys:
        directions = [0,1]*(ROUNDS//2)
        rng.shuffle(directions)
        flips[key] = directions
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for key in keys:
            yield (i,*key,flips[key][i])


def reps(n,w,mode):
    if mode in ("single","zed"):
        return 1
    if (n,w) in LARGE:
        return 2
    return min(131072,max(1,1048576//max(1,n+w//4)))


def driver():
    source = (DIV/"driver.c").read_text()
    condition = "n>65536 || r>=2147483647 || w>1024"
    assert source.count(condition)==1
    return source.replace(condition,"n>500000 || r>=2147483647 || w>65537")


def program(mode, store="bind1"):
    path = ROOT/(PROGRAMS[mode] if mode in ("array","pool") else TASKS[store])
    return path.read_text()


def kernel(mode, source):
    code,info = emit(source,mode if mode in MODES else "local")
    layout = info["run"].get("compact_store",{}).get("layout","")
    assert layout == {"local":"Local","birth":"Birth","packed":"Birth48"}.get(mode,"")
    return code,layout


def build(app, cc, mode):
    if mode in FOREIGN:
        return assemble(app, cc, "queue", mode)
    with TemporaryDirectory() as work:
        d = Path(work)
        def run(*cmd):
            sp.run([cc,"-std=c11",*FLAGS,*cmd],cwd=d,check=True)
        host = driver()
        (d/"driver.c").write_text(host)
        source = (DIV.parent/"queue.c").read_text() if mode=="c" else program(mode)
        start = perf_counter_ns()
        if mode=="c":
            text,layout,emission = source,"",0
        else:
            text, layout = kernel(mode,source)
            emission = perf_counter_ns()-start
        (d/"lib.c").write_text(text)
        run("-I", DIV.parent, "-c", "lib.c", "-o", "lib.o")
        built = perf_counter_ns()-start
        run("-DCALL=fn_run", "-c", "driver.c", "-o", "driver.o")
        run("driver.o","lib.o","-lm","-ldl","-pthread","-o","app")
        elapsed = perf_counter_ns()-start
        shutil.move(d/"app",app)
    binary = app.read_bytes()
    size = int(sp.check_output(["size",app]).splitlines()[1].split()[0])
    return dict(cc=cc,mode=mode,task="queue",layout=layout,emit_ns=emission,object_ns=built,
                total_ns=elapsed,sources=[digest(source.encode())],generated=[digest(text.encode())],
                binary=digest(binary),elf_bytes=len(binary),text_bytes=size,host=digest(host.encode()))


@lru_cache(None)
def answers(mode):
    rows = list(cases())
    if mode not in FOREIGN:
        rows += [(n,42,w) for n,w in LARGE+SHORT]
    if mode=="zed":
        rows = rows[:1980]
    return (len(rows),"".join(f"{n} {r} {w}\n" for n,r,w in rows),
            "".join(f'{expected("queue",*args)}\n' for args in rows))


def verify(app, mode):
    n,data,out = answers(mode)
    trial = sp.run([app],input=data,text=True,capture_output=True)
    assert (trial.returncode,trial.stdout,trial.stderr)==(0,out,""),(mode,trial.stderr[:200])
    return n


def pair(apps,i,cc,n,w,left,right,ba):
    count = reps(n,w,right)
    modes = left,right
    values = [None,None]
    correct = expected("queue",n,42,w)
    for index in (ba,1-ba):
        mode = modes[index]
        app = apps[cc,"c" if mode=="single" else mode]
        trial = sp.run([app,str(n),"42",str(w),str(count)],capture_output=True,check=True,text=True)
        assert not trial.stderr
        time,word,peak = map(int,trial.stdout.split())
        assert time>0 and word==correct and peak>0
        values[index] = time,peak
    (a,x),(b,y) = values
    return i,cc,"queue",n,w,left,right,ba,count,a,b,x,y,correct


def run(folder,seed,check_only):
    folder.mkdir()
    with TemporaryDirectory() as work:
        apps = {}
        meta = dict(seed=seed,env=environment(),builds=[],
                    scripts=stamp(HERE/"paired.py",HERE/"extend.py"))
        for cc,mode in targets():
            app = Path(work)/f"{cc}-{mode}"
            row = build(app,cc,mode)
            row["checks"] = verify(app,mode)
            apps[cc,mode] = app
            meta["builds"].append(row)
            print(app.name,row["checks"],flush=True)
        (folder/"builds.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")
        if check_only:
            return
        with (folder/"pairs.csv").open("x",newline="") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(COLUMNS)
            for args in plan(seed):
                writer.writerow(pair(apps,*args))
                if args[1:-1]==("gcc",8,7,"c","c"):
                    print("round",args[0],flush=True)
                    stream.flush()


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("seed",type=int,choices=SEEDS)
    parser.add_argument("--check-only",action="store_true")
    args = parser.parse_args()
    if not __debug__ or (not args.check_only and os.sched_getaffinity(0)!={0}):
        parser.error("keep assertions, pin measurements to CPU 0")
    run(args.folder,args.seed,args.check_only)
