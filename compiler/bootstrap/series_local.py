"""Timed B4 scratch comparison with an old batch and single-process controls."""

from argparse import ArgumentParser
import csv
from itertools import permutations, product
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

import series_cost as base
from series_cost import HERE, TAGS, FIELDS, encoded, driver_time
from native_time import stamp

SEEDS = {"first": 32401, "second": 32402}
ROLES = ("single", "series", "local", "local2")
SHORT = ("small1", "small16", "mixed")


def cases():
    docs = base.documents()
    items = {name: docs[name] for name in SHORT}
    for order in permutations(range(4)):
        items["p" + "".join(map(str, order))] = [docs["large"][i] for i in order]
    items["repeat"] = [docs["large"][1]] * 16
    return items


def schedule(names, seed):
    # Same rotational balance as series_cost, extended to different round counts.
    rng = Random(seed)
    for short, count in ((False, 64), (True, 256)):
        groups = list(product([n for n in names if (n in SHORT) == short], TAGS))
        half = []
        for b in range(count // 8):
            starts = {key: rng.sample(ROLES, 4) for key in groups}
            for offset in range(4):
                for key in rng.sample(groups, len(groups)):
                    labels = starts[key]
                    half.append((b * 4 + offset, *key, labels[offset:] + labels[:offset]))
        for rev in (False, True):
            for r, name, tag, roles in half:
                for role in reversed(roles) if rev else roles:
                    yield r + rev * (count // 2), name, tag, role


def fingerprints():
    rows = (HERE / "diagnostic-results/series-local.txt").read_text().splitlines()[:4]
    return {tag: sha for _, tag, sha in map(str.split, rows)}


def build(root):
    stats = base.build(root)
    for tag in TAGS:
        app = root / (tag + "-local")
        start = perf_counter_ns()
        sp.run(["bash", "build_series_check.sh", "--local", "--cc", tag.split("-")[1],
                root / tag, app], cwd=HERE, check=True, timeout=120)
        stats[tag]["build_ns"].append(perf_counter_ns() - start)
        stats[tag]["local"] = stamp(app.read_bytes())
        assert stats[tag]["local"][1] == fingerprints()[tag]
    return stats


def execute(root, paths, tag, role):
    if role.startswith("local"):
        yield base.sample(root, root / (tag + "-local"), Path("/dev/null"), paths)
    else:
        yield from base.execute(root, paths, tag, role)


def prepare(root, docs):
    paths, replies, info = {}, {}, {}
    for name, items in docs.items():
        paths[name] = [root / (name + "-" + str(i)) for i in range(len(items))]
        for path, (raw, _) in zip(paths[name], items, strict=True):
            path.write_bytes(raw)
        for tag, role in product(TAGS, ROLES):
            rows = [v for _, _, v in execute(root, paths[name], tag, role)]
            if role == "single":
                for (raw, code), (rc, out, err) in zip(items, rows, strict=True):
                    assert rc == code and not out and bool(err) == bool(rc)
                    if err:
                        base.native_time.dc.decode(raw, err)
                answer = b"".join(encoded(rc, err) for rc, _, err in rows)
                assert replies.setdefault((name, "series"), [(0, answer, b"")]) == [(0, answer, b"")]
            key = name, "single" if role == "single" else "series"
            assert replies.setdefault(key, rows) == rows
        info[name] = dict(inputs=[stamp(raw) for raw, _ in items])
        for mode in ("single", "series"):
            info[name][mode] = [[rc, stamp(out), stamp(err)] for rc, out, err in replies[name, mode]]
    return paths, replies, info


def run(root, dest, series):
    assert os.sched_getaffinity(0) == {0}
    assert not any(key.startswith("MALLOC_") or key == "GLIBC_TUNABLES" for key in os.environ)
    rev = driver_time.revision(HERE)
    dest.mkdir()
    stats = build(root)
    docs = cases()
    paths, replies, info = prepare(root, docs)
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in ("gcc", "clang")],
                revision=rev, series=series, seed=SEEDS[series], binaries=stats, cases=info,
                meter=stamp((root / "meter").read_bytes()))
    (dest / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    start = perf_counter_ns()
    with (dest / "raw.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for key in schedule(docs, SEEDS[series]):
            r, name, tag, role = key
            mode = "single" if role == "single" else "series"
            calls = execute(root, paths[name], tag, role)
            for i, ((ns, rss, reply), want) in enumerate(zip(calls, replies[name, mode], strict=True)):
                assert reply == want, (key, i)
                writer.writerow((*key, i, ns, rss, reply[0], len(reply[1]), len(reply[2])))
    (dest / "elapsed_ns.txt").write_text(str(perf_counter_ns() - start) + "\n")
    assert driver_time.revision(HERE) == rev


def read(folder, series):
    env = json.loads((folder / "manifest.json").read_text())
    assert env["series"] == series and env["seed"] == SEEDS[series] and env["cpu"] == [0]
    prev = json.loads((HERE / "series-cost/first/manifest.json").read_text())
    assert env["meter"] == prev["meter"]
    for tag, sha in fingerprints().items():
        row = env["binaries"][tag]
        assert row["local"][1] == sha
        assert all(row[k] == prev["binaries"][tag][k] for k in ("manifest", "single", "series"))
    docs = cases()
    assert env["cases"].keys() == docs.keys()
    for name, items in docs.items():
        entry = env["cases"][name]
        assert entry["inputs"] == [list(stamp(raw)) for raw, _ in items]
        if name in SHORT:
            assert entry == prev["cases"][name]
        else:
            assert entry["single"] == [[0, list(stamp(b"")), list(stamp(b""))]] * len(items)
            assert entry["series"] == [[0, list(stamp(encoded(0, b"") * len(items))), list(stamp(b""))]]
    groups = {}
    with (folder / "raw.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for r, name, tag, role in schedule(docs, SEEDS[series]):
            wall = peak = 0
            mode = "single" if role == "single" else "series"
            for i, (status, out, err) in enumerate(env["cases"][name][mode]):
                row = next(reader, None)
                assert row and row[:5] == [str(r), name, tag, role, str(i)]
                ns, rss, rc, stdout, stderr = map(int, row[5:])
                assert ns > 0 and rss >= 0 and (rc, stdout, stderr) == (status, out[0], err[0])
                wall += ns
                peak = max(peak, rss)
            groups.setdefault((name, tag, r), {})[role] = (wall, peak)
        assert next(reader, None) is None
    return env, groups


def report(folder, series):
    env, groups = read(folder, series)
    print(series, env["revision"])
    print("case tag single_us old_us local_us local/single AB BA local/old AA single_KiB old_KiB local_KiB local_min local_max gate")
    passed = True
    for name, tag in product(env["cases"], TAGS):
        rounds = 256 if name in SHORT else 64
        blocks = [groups[name, tag, r] for r in range(rounds)]
        assert all(set(p) == set(ROLES) for p in blocks)
        times = [median(p[k][0] for p in blocks) / 1000 for k in ROLES[:3]]
        def ratio(control, rows=blocks):
            return median(p["local"][0] / p[control][0] for p in rows)
        a = [list(p).index("single") < list(p).index("local") for p in blocks]
        assert sum(a) * 2 == rounds
        orders = [ratio("single", [p for p, f in zip(blocks, a) if f == flag]) for flag in (True, False)]
        values = [ratio("single"), *orders, ratio("series"), ratio("local2")]
        rss = [[p[k][1] for p in blocks if p[k][1]] for k in ROLES[:3]]
        peaks = [median(v) if v else None for v in rss]
        if name in SHORT:
            ok = values[0] < .80 and max(orders) < .85 and values[3] <= 1.10 and .95 <= values[4] <= 1.05
        else:
            ok = (all(len(v) == rounds for v in rss) and peaks[2] <= 1.10 * peaks[0]
                  and peaks[2] <= .85 * peaks[1] and values[3] <= 1.10)
        if name != "small1":
            passed &= ok
        print(name, tag, *(f"{v:.2f}" for v in times), *(f"{v:.7f}" for v in values),
              *(f"{v:g}" if v else "-" for v in peaks), min(rss[2], default="-"), max(rss[2], default="-"),
              "info" if name == "small1" else "pass" if ok else "fail")
    print("primary", passed)
    for row in env["binaries"].values():
        assert min(row.pop("build_ns")) > 0
    env.pop("series")
    env.pop("seed")
    return env


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("directory", type=Path)
    opt.add_argument("--run", choices=SEEDS)
    args = opt.parse_args()
    if args.run:
        with tempfile.TemporaryDirectory() as work:
            folder = args.directory / args.run
            run(Path(work), folder, args.run)
            report(folder, args.run)
    else:
        first, second = [report(args.directory / key, key) for key in SEEDS]
        assert first == second
        print("matched manifests")
