"""Existing Zed release bridge vs the two hand-written C libraries."""
from argparse import ArgumentParser
import csv
import json
import os
from pathlib import Path
from random import Random
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HOME = Path(__file__).resolve().parent
TRIAL = HOME.parent
sys.path[:0] = [str(TRIAL),str(HOME/"wallet")]
import bridge
from cards import digest, config
from forge import BASE, build
from records import save_csv, table
from vectors import read
from wq_measure import COLUMNS, PARTS, meter, sample, stamp

SEEDS = 29401,29402
ROUNDS = 24


def keys():
    return [(t,b,v) for t in BASE for b in range(6) for v in (*BASE[t],"zed")]


def schedule(seed):
    rng = Random(seed)
    arms = [(t,b,p,a,v) for t in BASE for b in range(6) for p in PARTS
            for a,v in [(BASE[t][0],BASE[t][0]),(BASE[t][0],"zed"),(BASE[t][1],"zed")]]
    orders = {}
    for arm in arms:
        orders[arm] = ["AB","BA"]*(ROUNDS//2)
        rng.shuffle(orders[arm])
    for i in range(ROUNDS):
        rng.shuffle(arms)
        for k in arms:
            yield seed,i,*k,orders[k][i]


def old():
    result={(r["task"],int(r["block"]),r["name"]):r["sha"]
            for r in table(TRIAL/"measurements"/"builds-29102.csv") if r["name"] in BASE[r["task"]]}
    for task,folder in (("W","wallet"),("Q","queue")):
        for report in ("checked","rebuilt"):
            for line in (HOME/folder/(report+".jsonl")).read_text().splitlines():
                r = json.loads(line)
                k=task,r["block"],"zed"
                assert result.setdefault(k,r["sha"])==r["sha"]
                if task=="W":
                    assert result.setdefault("lib",r["lib_sha"])==r["lib_sha"]
    return result


def zed(exe, task, b, *, timings=None):
    with TemporaryDirectory() as work:
        root=Path(work)
        flags=["-std=c11","-O3","-march=native"]
        env=dict(os.environ, HOME=work, TMPDIR=work)
        times=[]
        def run(*cmd):
            start=monotonic_ns()
            p=sp.run(cmd, cwd=root, env=env, capture_output=True, timeout=100)
            times.append(monotonic_ns()-start)
            if p.returncode:
                raise RuntimeError(cmd,p.returncode,p.stdout[-400:],p.stderr[-800:])

        name="wallet" if task=="W" else "queue"
        extra=[]
        folder=HOME/name
        if task=="W":
            unit=bridge.source(*config(task,b))
            adapter="adapter.c"
            (root/adapter).write_text(bridge.adapter())
            shutil.copyfile(folder/"output.c",root/"output.c")
            extra.append("-Wl,-rpath,$ORIGIN")
        else:
            unit=(folder/"queue.zed").read_text()
            selector,mult=config(task,b)
            unit=unit.replace("SELECTOR",str(selector)).replace("MULT",str(mult))
            adapter="queue_adapter.c"
            shutil.copyfile(folder/adapter,root/adapter)
        (root/(name+".zed")).write_text(unit)
        shutil.copyfile(TRIAL/"driver.c",root/"driver.c")
        run("zedc","build","--c-library","--opt","release",name+".zed","-o","libtmp.a")
        abi=json.loads((root/(name+".abi.json")).read_text())
        assert abi["version"]=="0.9.0" and not abi["uses_arena"]
        run("gcc",*flags,"-c",adapter,"-o","adapter.o")
        run("gcc",*flags,*(["-DWALLET"] if task=="W" else []),"-c","driver.c","-o","driver.o")
        library=""
        if task=="W":
            run("gcc",*flags,"-shared","-fPIC","output.c","-o","libput.so")
            dest=exe.parent/"libput.so"
            library=digest((root/"libput.so").read_bytes())
            assert not dest.exists() or library==digest(dest.read_bytes())
            if not dest.exists():
                (root/"libput.so").rename(dest)
        run("gcc","driver.o","adapter.o","libtmp.a","-o","check","-lm","-ldl","-pthread",*extra)
        (root/"check").rename(exe)
        if timings is not None:
            timings.extend(times)
        return dict(sha=digest(exe.read_bytes()), bytes=exe.stat().st_size, build_ns=sum(times),
                    unit_ns=times[0], lib=library)


def series(folder, vectors, seed, root):
    tools=meter(root)
    builds, exes, warm=[], {}, []
    refs=old()
    for k in keys():
        task,b,name=k
        exe=exes[k]=root/f"{task}-{b}-{name}"
        if name=="zed":
            info=zed(exe,task,b)
        else:
            data=build(exe,task,b,name)
            info={f:data[f] for f in ("sha","bytes","build_ns","unit_ns")}
            info["lib"]=""
        assert refs[k]==info["sha"], (k,info)
        if task=="W" and name=="zed":
            assert info["lib"]==refs["lib"]
        builds.append(dict(task=task,block=b,name=name,seed=seed,**info))
    save_csv(folder/f"builds-{seed}.csv",builds)
    data={(t,b,p):read(vectors,t,p,b) for t in BASE for b in range(6) for p in PARTS}
    for (t,b,name), exe in exes.items():
        for p in PARTS:
            ns, wall, kib=sample(tools,exe,data[t,b,p])
            warm.append(dict(task=t,block=b,name=name,part=p,seed=seed,ns=ns,wall=wall,kib=kib))
    save_csv(folder/f"warm-{seed}.csv",warm)
    print(stamp(),seed,"warm",flush=True)
    with (folder/f"pairs-{seed}.csv").open("x",newline="") as f:
        out=csv.writer(f,lineterminator="\n")
        out.writerow(COLUMNS)
        last=-1
        for line in schedule(seed):
            _,i,t,b,p,a,name,order=line
            if last!=i:
                f.flush()
                last=i
                print(stamp(),seed,"round",i+1,flush=True)
            sol={"A":exes[t,b,a],"B":exes[t,b,name]}
            pair={s:sample(tools,sol[s],data[t,b,p]) for s in order}
            out.writerow([*line,*(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(),seed,"finished",flush=True)


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("vectors",type=Path)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    if not __debug__ or os.sched_getaffinity(0)!={0}:
        parser.error("keep assertions, use taskset -c 0")
    args.folder.mkdir()
    def info(*cmd):
        return sp.check_output(cmd,text=True).strip().splitlines()[0]
    meta=dict(start=stamp(), revision=info("git","rev-parse","HEAD"), gcc=info("gcc","--version"),
              zedc=digest(Path(shutil.which("zedc")).read_bytes()), host=info("uname","-smr"),
              runtime=digest(Path(os.environ["ZED_RT_ARCHIVE"]).read_bytes()),
              cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
              affinity=sorted(os.sched_getaffinity(0)))
    for seed in SEEDS:
        with TemporaryDirectory() as work:
            series(args.folder,args.vectors,seed,Path(work))
    meta["end"]=stamp()
    (args.folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")
