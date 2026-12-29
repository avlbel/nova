"""Independent builds and randomized neighboring pairs for the six Wallet versions."""
from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory
from time import monotonic_ns

from wallet_lab import (ARMS, CC, CHECK_ENV, N, PARTS, RETRY, build, command, digest,
                        inputs, native_sources, nova_source, originals, read)
from records import save_csv
from wq_measure import meter, sample
from wq_seal import verify

SEEDS = 29201,29202
COUNT = 24


def stamp():
    return datetime.now(timezone.utc).isoformat()


def keys():
    return [(cc,b,name) for cc in CC for b in range(6) for name in ARMS]


def groups():
    return [(cc,b,part,a,name) for cc,b,name in keys() for part in PARTS
            for a in ARMS[:1 if name in ARMS[:2] else 2]]


def schedule(seed):
    rng = Random(seed)
    arms = groups()
    orders = {}
    for g in arms:
        orders[g] = ["AB","BA"]*(COUNT//2)
        rng.shuffle(orders[g])
    for i in range(COUNT):
        rng.shuffle(arms)
        for g in arms:
            yield seed,i,*g,orders[g][i]


def source(files, b, name):
    if name in ARMS[:2]:
        return native_sources(b)[name], ""
    return nova_source(files[b], name)


def fixtures(vectors, all_parts=False):
    for b in range(6):
        for part in (("probe",*PARTS) if all_parts else PARTS):
            path, raw = read(vectors, "W", part, b)
            yield (b,part), (path,raw*N)


def controls(files, vectors, root):
    prev = originals()
    for b in range(6):
        (root/"solution.nova").write_bytes(files[b])
        command(root, "python3", "-BS", str(RETRY.parents[1]/"nova01.py"),
                "--library", "--opt-ranges", "--emit-c", "solution.nova", "-o","cli.c")
        from forge import adapter
        assert source(files,b,"stock")[0] == (root/"cli.c").read_text()+"\n"+adapter("W",True)
        for name in ARMS[:3]:
            info = build(root,"gcc",name,source(files,b,name)[0],original=True)
            assert info["sha"] == prev[str(b),name]
            yield ["original", b, name, info["sha"]]
    inputs = dict(fixtures(vectors, True))
    for b in range(6):
        for name in ARMS:
            unit, plan = source(files, b, name)
            info = build(root, "gcc", name, unit, san=True)
            for part in ("probe",*PARTS):
                path, expected = inputs[b,part]
                with path.open("rb") as f:
                    p = sp.run([root/"exec"], stdin=f, env=CHECK_ENV, capture_output=True, timeout=90)
                assert p.returncode==0 and not p.stderr and p.stdout[8:]==expected, (b,name,part,p.stderr[:300])
            yield ["ASan+UBSan", b, name, info["source"], plan]


def series(folder, vectors, seed, files, root):
    tmp = meter(root)
    builds, exes, warm, exports = [], {}, [], {}
    for cc,b,name in keys():
        path = exes[cc,b,name] = root/f"{cc}-{b}-{name}"
        start = monotonic_ns()
        unit, plan = source(files,b,name)
        elapsed = monotonic_ns()-start
        info = build(root,cc,name,unit)
        (root/"exec").rename(path)
        key = (b, name if name in ARMS[:2] else "nova")
        assert exports.setdefault(key,info["exports"]) == info["exports"]
        assert info["public"] == (1 if name in ARMS[:2] else 25)
        builds.append(dict(cc=cc,block=b,name=name,seed=seed,emit_ns=elapsed,**info))
    save_csv(folder/f"builds-{seed}.csv", builds)
    data = dict(fixtures(vectors))
    for (cc,b,name), exe in exes.items():
        for part in PARTS:
            ns, wall, kib = sample(tmp,exe,data[b,part])
            warm.append(dict(cc=cc,block=b,name=name,part=part,seed=seed,ns=ns,wall=wall,kib=kib))
    save_csv(folder/f"warm-{seed}.csv",warm)
    print(stamp(),seed,"warm",flush=True)
    with (folder/f"pairs-{seed}.csv").open("x", newline="") as f:
        out = csv.writer(f,lineterminator="\n")
        out.writerow("seed round cc block part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split())
        last = -1
        for line in schedule(seed):
            _,i,cc,b,part,a,name,order = line
            if last!=i:
                f.flush()
                print(stamp(),seed,"round",i+1,flush=True)
                last=i
            arms = {"A":exes[cc,b,a],"B":exes[cc,b,name]}
            pair = {side:sample(tmp,arms[side],data[b,part]) for side in order}
            out.writerow([*line, *(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(),seed,"finished",flush=True)


def main():
    parser = ArgumentParser()
    parser.add_argument("vectors", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    verify()
    files = inputs()
    if not args.new:
        with TemporaryDirectory() as work:
            for row in controls(files,args.vectors,Path(work)):
                print(json.dumps(row),flush=True)
        return
    if os.sched_getaffinity(0) != {0}:
        parser.error("use taskset -c 0")
    args.new.mkdir()
    meta = dict(start=stamp(), host=command(RETRY,"uname","-smr").strip(),
                cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                affinity=sorted(os.sched_getaffinity(0)), revision=command(RETRY,"git","rev-parse","HEAD").strip(),
                tools={cc:command(RETRY,cc,"--version").splitlines()[0] for cc in CC})
    print(stamp(),"start",flush=True)
    for seed in SEEDS:
        with TemporaryDirectory() as work:
            series(args.new,args.vectors,seed,files,Path(work))
    meta["end"] = stamp()
    (args.new/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    main()
