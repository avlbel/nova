"""Two independent native builds. Replay raw pairs and pool equal Nova images."""
from collections import defaultdict
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
import re
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from bench import CC, COMPILER, HERE, MANUAL, compile_c, controls
from oracle import PARTS, digest, workloads
from external.build import build, names as others

sys.path.insert(0, str(COMPILER/"trials/retry"))
from records import save_csv, table
from scoring import summarize
from wq_measure import ROUNDS, meter, sample

SEEDS = (29171, 29172)
COLUMNS = "seed round cc part base name order a_ns b_ns a_wall b_wall a_kib b_kib".split()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    h = sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def environment(external):
    tools = {}
    commands = ["gcc", "clang", "ld", "python3"]
    if external:
        commands += ["g++","clang++","rustc","goose","zig","go","blood","zedc"]
    for cmd in commands:
        arg = "version" if cmd in ("zig","go") else "--version"
        p = sp.run([cmd,arg], capture_output=True, check=True)
        tools[cmd] = [(p.stdout+p.stderr).decode().splitlines()[0], sha(shutil.which(cmd))]
    cpu = Path("/proc/cpuinfo").read_text().split("\n\n")[0]
    head = sp.run(["git","rev-parse","HEAD"], cwd=COMPILER, capture_output=True, text=True)
    return dict(tools=tools, host=platform.platform(), cpu=cpu.split("model name")[1].splitlines()[0].strip(),
                affinity=sorted(os.sched_getaffinity(0)), quota=Path("/sys/fs/cgroup/cpu.max").read_text().strip(),
                zed_rt=sha(os.environ["ZED_RT_ARCHIVE"]) if external and os.getenv("ZED_RT_ARCHIVE") else "",
                revision=head.stdout.strip() if not head.returncode else "")


def variants(entries, external):
    items = {name:None for name in MANUAL}
    if external:
        items.update({name:None for name in others})
    if entries is None:
        items.update(controls())
    else:
        for path in sorted(entries.iterdir()):
            if path.suffix != ".c" or not re.fullmatch("[a-z][a-z0-9_]*", path.stem):
                raise ValueError(f"unexpected file in entries: {path.name}")
            assert path.stem not in (*MANUAL,*others)
            items[path.stem] = path.read_bytes().decode()
    assert any(v for v in items.values())
    return items


def bases(name):
    return MANUAL[:1] if name in (*MANUAL,*others) else MANUAL


def schedule(keys, seed):
    rng = Random(seed)
    arms = [(cc, part, a, name) for cc,name in keys for part in PARTS for a in bases(name)]
    orders = {}
    for key in arms:
        orders[key] = ["AB", "BA"] * (ROUNDS // 2)
        rng.shuffle(orders[key])
    for r in range(ROUNDS):
        rng.shuffle(arms)
        for key in arms:
            yield seed, r, *key, orders[key][r]


def series(seed, out, root, inputs, items):
    tool = meter(root)
    builds, exes, warm = [], {}, []
    for cc in CC:
        for name, code in items.items():
            dest = root/f"{cc}-{name}"
            dest.mkdir()
            start = monotonic_ns()
            if name in others:
                exe = build(dest, name, cc)
                detail = dict(unit_ns="", driver_ns="", link_ns="")
                source = ""
            else:
                exe, detail = compile_c(dest, name, cc, code)
                source = digest(code.encode()) if code else sha(HERE/(name+".c"))
            elapsed = monotonic_ns()-start
            exes[cc,name] = exe
            lib = dest/"libcells.so"
            builds.append(dict(seed=seed, cc=cc, name=name, source=source,
                               sha=sha(exe), bytes=exe.stat().st_size, build_ns=elapsed,
                               lib=sha(lib) if lib.exists() else "",
                               lib_bytes=lib.stat().st_size if lib.exists() else 0, **detail))
    save_csv(out/f"builds-{seed}.csv", builds)
    for (cc,name), exe in exes.items():
        for part in PARTS:
            ns, wall, rss = sample(tool, exe, inputs[part])
            warm.append(dict(seed=seed, cc=cc, name=name, part=part, ns=ns, wall=wall, kib=rss))
    save_csv(out/f"warm-{seed}.csv", warm)
    print(stamp(), seed, "warmed", len(exes), "binaries", flush=True)
    with (out/f"pairs-{seed}.csv").open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        previous = -1
        for line in schedule(exes, seed):
            _, r, cc, part, a, name, order = line
            if previous != r:
                f.flush()
                previous = r
            exe = {"A":exes[cc,a], "B":exes[cc,name]}
            pair = {side:sample(tool, exe[side], inputs[part]) for side in order}
            writer.writerow([*line, *(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(), seed, "finished", flush=True)


def measure(out, entries, external=False):
    if not __debug__ or os.sched_getaffinity(0) != {0}:
        raise SystemExit("keep assertions, use taskset -c 0")
    items = variants(entries, external)
    meta = environment(external)
    meta["start"] = stamp()
    out.mkdir()
    with TemporaryDirectory() as work:
        inputs, hashes = {}, {}
        for part, (data, reply) in workloads():
            path = Path(work)/part
            path.write_bytes(data)
            hashes[part] = dict(input=digest(data), expected=digest(reply))
            inputs[part] = path, reply
        meta["inputs"] = hashes
        for seed in SEEDS:
            with TemporaryDirectory() as tmp:
                series(seed, out, Path(tmp), inputs, items)
    meta["end"] = stamp()
    (out/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")
    stats, rows, quality = cells(out)
    save_csv(out/"groups.csv",stats)
    save_csv(out/"summary.csv",rows)
    print(json.dumps(quality, sort_keys=True))


def cells(out):
    """Return all group medians, per-solution worst cases and validity checks."""
    builds, groups, peak = {}, defaultdict(list), defaultdict(int)
    aliases = defaultdict(list)
    stable = True
    for seed in SEEDS:
        found = {}
        for row in table(out/f"builds-{seed}.csv"):
            k = cc,name = row["cc"],row["name"]
            assert k not in found and int(row["seed"]) == seed
            assert len(row["sha"]) == 64 and int(row["bytes"]) > 0 and int(row["build_ns"]) > 0
            found[k] = row["sha"],row["source"]
            if name not in others:
                assert len(row["source"]) == 64
                assert 0 < sum(int(row[f+"_ns"]) for f in ("unit","driver","link")) <= int(row["build_ns"])
        names = [name for cc,name in found if cc == CC[0]]
        assert names[:len(MANUAL)] == list(MANUAL) and any(len(bases(n))==2 for n in names)
        assert list(found) == [(cc,n) for cc in CC for n in names]
        assert all(found[CC[0],n][1] == found[CC[1],n][1] for n in names)
        if builds:
            assert list(builds) == list(found)
            stable &= all(builds[k] == found[k] for k in found if k[1] not in others)
        else:
            builds = found
            for (cc,n), (elf,_) in builds.items():
                aliases[cc, n if n in (*MANUAL,*others) else elf].append(n)
        warms = table(out/f"warm-{seed}.csv")
        for r,(k,p) in zip(warms, ((k,p) for k in builds for p in PARTS), strict=True):
            assert (r["cc"],r["name"]) == k and int(r["seed"]) == seed
            assert r["part"] == p and 0 < int(r["ns"]) <= int(r["wall"]) and int(r["kib"]) > 0
            peak[k] = max(peak[k], int(r["kib"]))
        records = table(out/f"pairs-{seed}.csv")
        for row, expected in zip(records, schedule(builds,seed), strict=True):
            assert list(row) == COLUMNS and list(row.values())[:7] == list(map(str,expected))
            _, _, cc, part, a, name, order = expected
            values = tuple(map(int,list(row.values())[7:]))
            ax,bx,aw,bw,ar,br = values
            assert 0 < ax <= aw and 0 < bx <= bw and min(ar,br) > 0
            for key, rss in [((cc,a),ar), ((cc,name),br)]:
                peak[key] = max(peak[key],rss)
            kind = name if name in (*MANUAL,*others) else builds[cc,name][0]
            groups[cc,kind,a,seed,part].append((*values,order))
    indexed, stats, aa = defaultdict(dict), [], []
    for (cc,kind,a,seed,part), samples in sorted(groups.items()):
        s = summarize(samples)
        names = aliases[cc,kind]
        assert len(names)*ROUNDS == len(samples)
        stats.append(dict(cc=cc,names="+".join(names),base=a,seed=seed,part=part,**s))
        if a == kind:
            aa.append(s["ratio"])
        for n in names:
            indexed[cc,n,a][seed,part] = s
            peak[cc,n] = max(peak[cc,i] for i in names)
    assert len(aa) == len(CC)*len(PARTS)*len(SEEDS)
    rows = []
    for cc,n in builds:
        for a in bases(n):
            data = indexed[cc,n,a]
            assert len(data) == len(SEEDS)*len(PARTS)
            rows.append(dict(cc=cc,name=n,base=a,peak=peak[cc,n],
                             worst=max(x["ratio"] for x in data.values()),
                             orders=max(max(x["ab"],x["ba"]) for x in data.values())))
    quality = dict(builds=stable, rss=min(peak.values())>0, self=.95 <= min(aa) <= max(aa) <= 1.05)
    return stats,rows,quality


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    folder = Path(sys.argv[1])
    groups, rows, validity = cells(folder)
    for file, result in (("groups.csv",groups),("summary.csv",rows)):
        saved = table(folder/file)
        assert saved == [{k:str(v) for k,v in row.items()} for row in result]
    print(json.dumps(validity,sort_keys=True))
