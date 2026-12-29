"""Two Wallet revisions, one invocation per wallet. Same driver and oracle as #398."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import study, speed
import other

bench = speed.bench
ARMS = ("inplace", "value", "carry", "carry_root", *other.OTHERS)
SEEDS = 29185, 29186
COUNT = 24


def keys():
    return [(task, cc, b, name) for task in bench.TASKS for cc in bench.CC
            for b in other.BLOCKS for name in ARMS]


def schedule(seed):
    groups = [(*key, part) for key in keys() for part in bench.PARTS]
    rng = Random(seed)
    directions = {}
    for k in groups:
        directions[k] = ["AB", "BA"]*(COUNT//2)
        rng.shuffle(directions[k])
    for i in range(COUNT):
        rng.shuffle(groups)
        for k in groups:
            yield seed, i, *k, directions[k][i]


def sources(refs):
    known = bench.check_sources()
    seen = set()
    for line in (HERE/"checked.jsonl").read_text().splitlines():
        b, t, n, cc, san, sha, replies = json.loads(line)
        key = t, cc, b, n
        assert (key, san) not in seen and isinstance(san, bool)
        seen.add((key, san))
        record = refs[t, cc, b, "carry"]
        assert [record[p] for p in other.PARTS] == replies
        assert known.setdefault(key, sha) == sha
    assert seen == {(k, s) for k in keys() if k[-1] in other.OTHERS
                    for s in ((False, True) if k[-1] in other.INSTRUMENTED else (False,))}
    files = speed.inputs()
    for key in keys():
        t, cc, b, n = key
        raw = other.source(t, b, n) if n in other.OTHERS else speed.unit(t, files, b, n)[0]
        assert known[key] == speed.digest(raw.encode())
        yield key, raw


def series(folder, seed, root, fixtures, raw):
    tool = bench.meter(root)
    exes, builds, warm = {}, [], []
    for key, text in raw.items():
        t, cc, b, name = key
        exe = exes[key] = root/f"{t}-{cc}-{b}-{name}"
        start = monotonic_ns()
        if name in other.OTHERS:
            info = other.build(exe, t, cc, b, name)
        else:
            info = bench.build(root, cc, name, text)
            (root/"exec").rename(exe)
        elapsed = monotonic_ns()-start
        assert info["sha"] == speed.digest(exe.read_bytes())
        builds.append(dict(task=t, cc=cc, block=b, name=name, seed=seed,
                           source=speed.digest(text.encode()), sha=info["sha"], bytes=info["bytes"],
                           build_ns=elapsed, object=info.get("object", "")))
    speed.save_csv(folder/f"builds-{seed}.csv", builds)
    for (t, cc, b, n), exe in exes.items():
        for p in bench.PARTS:
            ns, wall, kib = bench.sample(tool, exe, fixtures[t,b,p])
            warm.append(dict(task=t, cc=cc, block=b, name=n, part=p, seed=seed,
                             ns=ns, wall=wall, kib=kib))
    speed.save_csv(folder/f"warm-{seed}.csv", warm)
    print(bench.stamp(), seed, "warm", flush=True)
    with (folder/f"pairs-{seed}.csv").open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow("seed round task cc block name part order a_ns b_ns a_wall b_wall a_kib b_kib".split())
        for line in schedule(seed):
            _, i, t, cc, b, n, p, order = line
            exe = {"A": exes[t,cc,b,"inplace"], "B": exes[t,cc,b,n]}
            pair = {s:bench.sample(tool, exe[s], fixtures[t,b,p]) for s in order}
            w.writerow([*line, *(v for values in zip(pair["A"], pair["B"]) for v in values)])
    print(bench.stamp(), seed, "finished", flush=True)


def measure(vectors, folder, raw):
    if os.sched_getaffinity(0) != {0}:
        raise SystemExit("use taskset -c 0")
    folder.mkdir()
    tool_names = ("gcc", "clang", "g++", "clang++", "goose", "rustc", "zig", "blood")
    from shutil import which
    meta = dict(start=bench.stamp(), affinity=sorted(os.sched_getaffinity(0)),
                cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                host=speed.command(speed.RETRY, "uname", "-smr").strip(),
                revision=speed.command(speed.RETRY, "git", "rev-parse", "HEAD").strip(),
                tools={n:speed.digest(Path(which(n)).read_bytes()) for n in tool_names})
    with TemporaryDirectory() as shared:
        fixtures = bench.fixture(vectors, Path(shared))
        for seed in SEEDS:
            with TemporaryDirectory() as work:
                series(folder, seed, Path(work), fixtures, raw)
    meta["end"] = bench.stamp()
    (folder/"env.json").write_text(json.dumps(meta, sort_keys=True, indent=1)+"\n")


def fields(r, seed):
    assert int(r["seed"]) == seed
    return r["task"], r["cc"], int(r["block"]), r["name"]


def verify(folder, raw, refs, main):
    import re
    meta = json.loads((folder/"env.json").read_text())
    assert meta["affinity"] == [0] and meta["start"] < meta["end"]
    reference = {}
    for previous in speed.SEEDS:
        for r in speed.table(main/f"builds-{previous}.csv"):
            k = fields(r, previous)
            if k in raw:
                assert reference.setdefault(k, r["sha"]) == r["sha"]
    cells = []
    for seed in SEEDS:
        builds = speed.table(folder/f"builds-{seed}.csv")
        assert [fields(r, seed) for r in builds] == keys()
        for row in builds:
            k = fields(row, seed)
            assert int(row["bytes"]) > 0 and int(row["build_ns"]) > 0
            assert re.fullmatch("[0-9a-f]{64}", row["sha"])
            assert row["source"] == speed.digest(raw[k].encode())
            if k[-1] not in other.OTHERS:
                assert reference[k] == row["sha"]
                if k in refs:
                    assert refs[k]["object"] == row["object"]
        warm = speed.table(folder/f"warm-{seed}.csv")
        groups = [(*k, p) for k in keys() for p in bench.PARTS]
        assert [(*fields(r, seed), r["part"]) for r in warm] == groups
        peaks, ratios = defaultdict(list), defaultdict(list)
        for k, r in zip(groups, warm):
            assert int(r["wall"]) >= int(r["ns"]) > 0 and int(r["kib"]) >= 0
            peaks[k].append(int(r["kib"]))
        pairs = speed.table(folder/f"pairs-{seed}.csv")
        for r, line in zip(pairs, schedule(seed), strict=True):
            k = *fields(r, seed), r["part"]
            assert (seed, int(r["round"]), *k, r["order"]) == line
            for side, arm in (("a", "inplace"), ("b", k[3])):
                assert int(r[side+"_wall"]) >= int(r[side+"_ns"]) > 0 and int(r[side+"_kib"]) >= 0
                peaks[(*k[:3], arm, k[4])].append(int(r[side+"_kib"]))
            ratios[k,r["order"]].append(int(r["b_ns"])/int(r["a_ns"]))
        for k in groups:
            ab, ba = ratios[k,"AB"], ratios[k,"BA"]
            assert len(ab) == len(ba) == COUNT//2
            assert len(peaks[k]) == 1+COUNT*((len(ARMS)+1) if k[3]=="inplace" else 1)
            t, cc, b, n, p = k
            cells.append(dict(task=t, cc=cc, block=b, name=n, part=p, seed=seed,
                              ratio=median(ab+ba), AB=median(ab), BA=median(ba),
                              peak=max(peaks[k]), unknown=peaks[k].count(0)))
    return cells


def summary(cells):
    for task in bench.TASKS:
        for cc in bench.CC:
            for n in ARMS:
                group = [r for r in cells if (r["task"],r["cc"],r["name"]) == (task,cc,n)]
                assert len(group) == 8
                controls = [r for r in cells if (r["task"],r["cc"],r["name"]) == (task,cc,"inplace")]
                yield dict(task=task, cc=cc, name=n,
                           low=min(r["ratio"] for r in group), high=max(r["ratio"] for r in group),
                           worst_order=max(max(r["AB"],r["BA"]) for r in group),
                           controls=sum(not .95<=r["ratio"]<=1.05 for r in controls),
                           peak=max(r["peak"] for r in group), unknown=sum(r["unknown"] for r in group))


def main():
    parser = ArgumentParser()
    parser.add_argument("--measure", type=Path, metavar="VECTORS")
    parser.add_argument("--runs", type=Path)
    parser.add_argument("--main", type=Path, default=HERE.parent/"timings")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not __debug__ or (args.measure or args.out) and not args.runs or args.measure and args.out:
        parser.error("keep assertions, pair --runs with --measure or --out")
    with study(), speed.study(HERE.parent/"checks") as refs:
        raw = dict(sources(refs))
        if args.measure:
            measure(args.measure, args.runs, raw)
        elif args.runs:
            cells = verify(args.runs, raw, refs, args.main)
            rows = list(summary(cells))
            if args.out:
                args.out.mkdir()
                speed.save_csv(args.out/"cells.csv", cells)
                speed.save_csv(args.out/"summary.csv", rows)
            else:
                for r in rows:
                    print(r)
        else:
            print(len(raw), "sources,", sum(len(list(schedule(seed))) for seed in SEEDS), "pairs")


if __name__ == "__main__":
    main()
