"""Wallet with the actual inner loop in Nova. One host call per wallet."""
from argparse import ArgumentParser
import csv
import json
import os
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HOME = Path(__file__).resolve().parent
sys.path.insert(0,str(HOME.parent/"forms"))
from wallet_lab import CC, N, PARTS, RETRY, build, command, digest
from native_loop import inputs, TASKS, source, vector, wrapper
from check_native import ARMS
from wq_measure import meter, sample, stamp
from records import save_csv

SEEDS=29301,29302
COUNT=24


def keys():
    return [(task,cc,b,arm) for task in TASKS for cc in CC for b in range(6) for arm in ARMS]


def schedule(seed):
    groups=[(t,cc,b,p,a,n) for t,cc,b,n in keys() for p in PARTS
            for a in ARMS[:1 if n in ARMS[:2] else 2]]
    rng=Random(seed)
    directions={}
    for k in groups:
        directions[k]=["AB","BA"]*(COUNT//2)
        rng.shuffle(directions[k])
    for i in range(COUNT):
        rng.shuffle(groups)
        for k in groups:
            yield seed,i,*k,directions[k][i]


def check_sources():
    known={}
    for row in (HOME/"checked.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,plan,replies=json.loads(row)
        k=t,cc,b,n
        assert known.setdefault(k,sha)==sha
        assert bool(plan)==(n=="owner")
        assert len(replies)==3
    assert set(known)==set(keys())
    return known


def fixture(vectors, scratch):
    files={}
    for task in TASKS:
        for part in PARTS:
            path=scratch/(task+"-"+part)
            for b in range(6):
                raw,expected=vector(task,vectors,part,b)
                if not b:
                    path.write_bytes(raw)
                assert path.read_bytes()==raw
                files[task,b,part]=(path,expected*N)
    return files


def series(folder,files,fixtures,seed,root):
    tool=meter(root)
    known=check_sources()
    exes,builds,warm,exports={},[],[],{}
    for k in keys():
        task,cc,b,name=k
        exe=exes[k]=root/f"{task}-{cc}-{b}-{name}"
        start=monotonic_ns()
        unit,plan=source(task,files,b,name)
        elapsed=monotonic_ns()-start
        assert digest(unit.encode())==known[k]
        assert unit.endswith(wrapper(task,name in ("stock","owner")))
        info=build(root,cc,name,unit)
        assert info["public"]==(1 if name in ARMS[:2] else 26)
        key=task,name in ARMS[:2]
        assert exports.setdefault(key,info["exports"])==info["exports"]
        (root/"exec").rename(exe)
        builds.append(dict(task=task,cc=cc,block=b,name=name,seed=seed,emit_ns=elapsed,**info))
    save_csv(folder/f"builds-{seed}.csv",builds)
    for (task,cc,b,name),exe in exes.items():
        for p in PARTS:
            ns,wall,kib=sample(tool,exe,fixtures[task,b,p])
            warm.append(dict(task=task,cc=cc,block=b,name=name,part=p,seed=seed,ns=ns,wall=wall,kib=kib))
    save_csv(folder/f"warm-{seed}.csv",warm)
    print(stamp(),seed,"warm",flush=True)
    with (folder/f"pairs-{seed}.csv").open("x",newline="") as out:
        w=csv.writer(out,lineterminator="\n")
        w.writerow("seed round task cc block part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split())
        last=-1
        for line in schedule(seed):
            _,i,t,cc,b,p,a,n,d=line
            if last!=i:
                out.flush()
                last=i
                print(stamp(),seed,"round",i+1,flush=True)
            sol={"A":exes[t,cc,b,a],"B":exes[t,cc,b,n]}
            pair={s:sample(tool,sol[s],fixtures[t,b,p]) for s in d}
            w.writerow([*line,*(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(),seed,"finished",flush=True)


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("vectors",type=Path)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    if not __debug__ or os.sched_getaffinity(0)!={0}:
        parser.error("keep assertions, use taskset -c 0")
    args.folder.mkdir()
    files=inputs()
    meta=dict(start=stamp(), host=command(RETRY,"uname","-smr").strip(),
              cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
              affinity=sorted(os.sched_getaffinity(0)),revision=command(RETRY,"git","rev-parse","HEAD").strip(),
              tools={cc:command(RETRY,cc,"--version").splitlines()[0] for cc in CC})
    print(stamp(),"start",flush=True)
    with TemporaryDirectory() as work:
        fixtures=fixture(args.vectors,Path(work))
        for seed in SEEDS:
            with TemporaryDirectory() as case:
                series(args.folder,files,fixtures,seed,Path(case))
    meta["end"]=stamp()
    (args.folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")
