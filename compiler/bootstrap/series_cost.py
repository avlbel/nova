"""One standalone series versus N separate B4 checks, preserving every process sample."""

from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import driver_time
import native_time
from series_replay import HERE, TAGS, encoded

ROLES = ("single", "series", "single2", "series2")
SEEDS = dict(pilot=32000, first=32001, second=32002)
FIELDS = "round name tag role index ns rss_kib status stdout stderr".split()
PRIMARY = ("small16", "mixed")


def documents():
    old = native_time.documents()
    good = [(f"fn f{i}(x:usize)->usize{{return x+{i}}}\n".encode(), 0) for i in range(16)]
    docs = {f"small{n}": good[:n] for n in (1, 2, 4, 8, 16)}
    bad = [(old[key][0], 2) for key in ("empty", "utf8", "range", "loan", "cycle", "profile", "check")]
    bad.append((b"fn f(", 2))
    paths = (HERE.parent / "versus_c/integration/sensor.nova", HERE.parent / "versus_c/stream/work.nova")
    success = [(p.read_bytes(), 0) for p in paths] + good[:6]
    docs["mixed"] = [row for pair in zip(success, bad, strict=True) for row in pair]
    docs["invalid"] = bad + bad[::-1]
    with tempfile.TemporaryDirectory() as work:
        sp.run(["bash", "-euc", 'source ./owner_sources.sh; owner_sources "$1"', "sources", work],
               cwd=HERE, check=True)
        checker = (Path(work) / "check.nova").read_bytes()
    docs["large"] = [(old[key][0], 0) for key in native_time.LARGE] + [(checker, 0)]
    assert sum(map(len, docs.values())) == 67
    return docs


def schedule(names, series, rounds):
    rng = Random(SEEDS[series])
    groups = list(product(names, TAGS))
    tasks = []
    for block in range(rounds // 8):
        orders = {key: rng.sample(ROLES, 4) for key in groups}
        for offset in range(4):
            for key in rng.sample(groups, len(groups)):
                order = orders[key]
                tasks.append((4 * block + offset, *key, order[offset:] + order[:offset]))
    for reverse in (False, True):
        for r, name, tag, roles in tasks:
            for role in reversed(roles) if reverse else roles:
                yield r + reverse * (rounds // 2), name, tag, role


def identities():
    sums = (HERE.parent / "versus_c/integration/counter_bench/kits.txt").read_text().split()
    log = (HERE / "diagnostic-results/series-check.txt").read_text().splitlines()
    paired = {tag: sha for _, tag, sha in (line.split() for line in log[:4])}
    return {tag: (digest, paired[tag]) for tag, digest in zip(TAGS, sums, strict=True)}


def build(root):
    sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
    stats = {}
    for tag, (digest, expected) in identities().items():
        profile, cc = tag.split("-")
        kit, app = root / tag, root / (tag + "-series")
        start = perf_counter_ns()
        sp.run(["bash", "build_b4.sh", "--cc", cc, "--profile", profile, kit],
               cwd=HERE, check=True, timeout=300)
        mid = perf_counter_ns()
        sp.run(["bash", "build_series_check.sh", "--cc", cc, kit, app],
               cwd=HERE, check=True, timeout=120)
        end = perf_counter_ns()
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
        assert native_time.stamp((kit / "SHA256SUMS").read_bytes())[1] == digest
        assert native_time.stamp(app.read_bytes())[1] == expected
        stats[tag] = dict(manifest=digest, single=native_time.stamp((kit / "check").read_bytes()),
                          series=native_time.stamp(app.read_bytes()), build_ns=[mid - start, end - mid])
    return stats


def sample(root, exe, src, paths):
    args = [root / "meter", root / "sample", exe, *paths]
    with src.open("rb") as stream, (root / "out").open("wb") as out, (root / "err").open("wb") as err:
        proc = sp.run(args, stdin=stream, stdout=out, stderr=err, timeout=30)
    ns, rss = map(int, (root / "sample").read_text().split())
    assert ns > 0 and rss >= 0
    return ns, rss, (proc.returncode, (root / "out").read_bytes(), (root / "err").read_bytes())


def execute(root, paths, tag, mode):
    if mode == "series":
        yield sample(root, root / (tag + "-series"), Path("/dev/null"), paths)
    else:
        for path in paths:
            yield sample(root, root / tag / "check", path, ())


def prepare(root, docs):
    paths, replies, info = {}, {}, {}
    for name, items in docs.items():
        paths[name] = [root / (name + str(index)) for index in range(len(items))]
        for path, (raw, _) in zip(paths[name], items, strict=True):
            path.write_bytes(raw)
        for tag, role in product(TAGS, ROLES):
            mode = role.rstrip("2")
            raw_rows = [item[2] for item in execute(root, paths[name], tag, mode)]
            if mode == "single":
                for (raw, expected), (rc, out, err) in zip(items, raw_rows, strict=True):
                    assert rc == expected and not out and bool(err) == bool(rc)
                    if err:
                        native_time.dc.decode(raw, err)
                answers = b"".join(encoded(rc, err) for rc, _, err in raw_rows)
                assert replies.setdefault((name, "series"), [(0, answers, b"")]) == [(0, answers, b"")]
            assert replies.setdefault((name, mode), raw_rows) == raw_rows
        info[name] = {"inputs": [native_time.stamp(raw) for raw, _ in items]}
        for mode in ("single", "series"):
            info[name][mode] = [[rc, native_time.stamp(out), native_time.stamp(err)]
                                for rc, out, err in replies[name, mode]]
    return paths, replies, info


def run(root, dest, series, rounds):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    rev = driver_time.revision(HERE)
    dest.mkdir()
    stats = build(root)
    docs = documents()
    paths, replies, info = prepare(root, docs)
    meta = dict(cpu=cpu, platform=platform.platform(), python=sys.version.split()[0],
                cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in ("gcc", "clang")],
                revision=rev, series=series, seed=SEEDS[series], rounds=rounds, binaries=stats,
                cases=info, meter=native_time.stamp((root / "meter").read_bytes()))
    (dest / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    start = perf_counter_ns()
    with (dest / "raw.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for key in schedule(docs, series, rounds):
            r, name, tag, role = key
            mode = role.rstrip("2")
            calls = execute(root, paths[name], tag, mode)
            for i, ((ns, rss, reply), want) in enumerate(zip(calls, replies[name, mode], strict=True)):
                assert reply == want, (key, i)
                writer.writerow((*key, i, ns, rss, reply[0], len(reply[1]), len(reply[2])))
    (dest / "elapsed_ns.txt").write_text(str(perf_counter_ns() - start) + "\n")
    assert driver_time.revision(HERE) == rev


def read(folder, series):
    env = json.loads((folder / "manifest.json").read_text())
    rounds = env["rounds"]
    assert rounds in range(8, 257, 8) and (series != "pilot" or rounds == 16)
    assert env["series"] == series and env["seed"] == SEEDS[series] and len(env["cpu"]) == 1
    for tag, (kit, binary) in identities().items():
        assert env["binaries"][tag]["manifest"] == kit
        assert env["binaries"][tag]["series"][1] == binary
    docs = documents()
    assert env["cases"].keys() == docs.keys()
    for name, items in docs.items():
        entry = env["cases"][name]
        assert entry["inputs"] == [native_time.stamp(raw) for raw, _ in items]
        assert [x[0] for x in entry["single"]] == [x[1] for x in items]
        assert len(entry["series"]) == 1 and entry["series"][0][0] == 0
    groups = {}
    with (folder / "raw.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for r, name, tag, role in schedule(docs, series, rounds):
            wall = peak = 0
            for i, (status, out, err) in enumerate(env["cases"][name][role.rstrip("2")]):
                row = next(reader, None)
                assert row and row[:5] == [str(r), name, tag, role, str(i)]
                ns, rss, rc, stdout, stderr = map(int, row[5:])
                assert ns > 0 and rss >= 0 and (rc, stdout, stderr) == (status, out[0], err[0])
                wall += ns
                peak = max(peak, rss)
            groups.setdefault((name, tag, r), {})[role] = (wall, peak)
        assert next(reader, None) is None
    assert len(groups) == 32 * rounds and all(set(v) == set(ROLES) for v in groups.values())
    return env, groups


def report(folder, series):
    env, groups = read(folder, series)
    rounds = env["rounds"]
    print(series, env["revision"], rounds)
    print("case tag single_us series_us ratio AB BA single_AA series_AA single_RSS series_RSS")
    passed = True
    for name, tag in product(env["cases"], TAGS):
        blocks = [groups[name, tag, r] for r in range(rounds)]
        a, b = ROLES[:2]
        ratios = [p[b][0] / p[a][0] for p in blocks]
        first = [list(p).index(a) < list(p).index(b) for p in blocks]
        assert sum(first) * 2 == len(blocks)
        orders = [median(t for t, f in zip(ratios, first) if f == flag) for flag in (True, False)]
        controls = [median(p[k + "2"][0] / p[k][0] for p in blocks) for k in (a, b)]
        ok = median(ratios) < .80 and max(orders) < .85 and all(.95 <= t <= 1.05 for t in controls)
        if name in PRIMARY and not ok:
            passed = False
        times = [median(p[k][0] for p in blocks) / 1000 for k in (a, b)]
        memory = []
        for key in (a, b):
            values = [p[key][1] for p in blocks if p[key][1]]
            memory.append(f"{median(values):g}/{len(values)}" if values else "-")
        print(name, tag, *(f"{v:.2f}" for v in times),
              *(f"{v:.7f}" for v in [median(ratios), *orders, *controls]), *memory)
    print("primary", "pilot only" if series == "pilot" else passed)
    return env


def compare(directory):
    x, y = [report(directory / s, s) for s in ("first", "second")]
    for data in (x, y):
        for info in data["binaries"].values():
            assert min(info.pop("build_ns")) > 0
        data.pop("series")
        data.pop("seed")
    assert x == y
    print("matched manifests")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("directory", type=Path)
    opt.add_argument("--run", choices=SEEDS)
    opt.add_argument("--rounds", type=int, choices=range(8, 257, 8))
    args = opt.parse_args()
    if args.run:
        if not args.rounds or (args.run == "pilot" and args.rounds != 16):
            opt.error("supply --rounds, 16 for pilot")
        with tempfile.TemporaryDirectory() as work:
            folder = args.directory / args.run
            run(Path(work), folder, args.run, args.rounds)
            report(folder, args.run)
    else:
        compare(args.directory)
