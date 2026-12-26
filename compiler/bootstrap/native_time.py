"""Measure two complete process paths for a B4 admission decision (Linux)."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import driver_check as dc
import driver_time as dt
import native_check as nc

SEEDS = {"pilot": 30500, "first": 30501, "second": 30502}
MODES = ("check", "emit")
ROLES = [f"{cc}-{mode}{repeat}" for cc in nc.CC for mode in MODES for repeat in ("", "2")]
FIELDS = "order round name role ns rss_kib status stdout stderr".split()
LARGE = ("parser", "generator", "checker")


def documents():
    docs = dt.inputs(nc.BASE)
    docs["checker"] = nc.source(), "ok"
    assert len(docs) == 15
    return docs


def schedule(names, series):
    rng = Random(SEEDS[series])
    blocks = 1 if series == "pilot" else 4
    tasks = []
    for block in range(blocks):
        orders = {name: rng.sample(ROLES, len(ROLES)) for name in names}
        for offset in range(len(ROLES)):
            for name in rng.sample(list(names), len(names)):
                order = orders[name]
                keys = order[offset:] + order[:offset]
                tasks.append((block * len(ROLES) + offset, name, keys))
    for direction in ("ab", "ba"):
        for r, name, keys in tasks:
            for role in keys if direction == "ab" else reversed(keys):
                yield direction, r, name, role


def stamp(data):
    return [len(data), sha256(data).hexdigest()]


def build(root):
    sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"],
           cwd=nc.HERE, check=True)
    stats = {}
    for cc in nc.CC:
        kit = root / cc
        for mode, cmd, path in (
            ("emit", ["build_b4.sh", "--cc", cc, kit], kit / "emit"),
            ("check", ["build_check.sh", "--cc", cc, kit, kit / "check"], kit / "check"),
        ):
            start = perf_counter_ns()
            sp.run(["bash", *cmd], cwd=nc.HERE, check=True, timeout=300)
            elapsed = perf_counter_ns() - start
            stats[cc + "-" + mode] = {"build_ns": elapsed, "file": stamp(path.read_bytes())}
            # driver_time.sample adds --diagnostics=json only for the 'json' role.
            target = cc + ("-quiet" if mode == "emit" else "-base")
            (root / target).symlink_to(path)
    return stats


def point(root, name, role):
    cc, mode = role.rstrip("2").split("-")
    key = cc + ("-json" if mode == "emit" else "-base")
    return dt.sample(root, name, key)


def validate(raw, code, mode, result):
    status, out, err = result
    assert (status == 0) == (code == "ok")
    assert bool(out) == (mode == "emit" and status == 0)
    if status:
        assert status == 2 and dc.decode(raw, err)["code"] == code
    else:
        assert not err


def run(root, dest, series):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    rev = dt.revision(nc.HERE)
    docs = documents()
    dest.mkdir()
    stats = build(root)
    expected, records = {}, {}
    for name, (raw, code) in docs.items():
        (root / name).write_bytes(raw)
        entry = records[name] = {"input": stamp(raw), "code": code}
        for role in ROLES:
            mode = role.rstrip("2").split("-")[1]
            _, _, reply = point(root, name, role)
            validate(raw, code, mode, reply)
            assert expected.setdefault((name, mode), reply) == reply
            entry[mode] = [reply[0], stamp(reply[1]), stamp(reply[2])]
        assert entry["check"][2] == entry["emit"][2]
    env = dict(cpu=cpu, platform=platform.platform(), python=sys.version.split()[0],
               cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in nc.CC],
               series=series, seed=SEEDS[series], revision=rev, base=nc.BASE,
               binaries=stats, cases=records, meter=stamp((root / "meter").read_bytes()))
    (dest / "manifest.json").write_text(json.dumps(env, indent=2) + "\n")
    with (dest / "raw.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for order, r, name, role in schedule(docs, series):
            ns, rss, reply = point(root, name, role)
            mode = role.rstrip("2").split("-")[1]
            assert ns > 0 and rss >= 0 and reply == expected[name, mode], (name, role)
            writer.writerow((order, r, name, role, ns, rss, reply[0], len(reply[1]), len(reply[2])))
    assert dt.revision(nc.HERE) == rev


def read(folder, series):
    env = json.loads((folder / "manifest.json").read_text())
    assert env["base"] == nc.BASE and env["series"] == series and env["seed"] == SEEDS[series]
    assert len(env["cpu"]) == 1
    docs = documents()
    for name, (raw, code) in docs.items():
        entry = env["cases"][name]
        assert entry["input"] == stamp(raw) and entry["code"] == code
        assert entry["check"][2] == entry["emit"][2]
        for mode in MODES:
            status, out, err = entry[mode]
            assert status == (0 if code == "ok" else 2)
            assert bool(out[0]) == (mode == "emit" and status == 0)
            assert bool(err[0]) == bool(status)
    groups = {}
    with (folder / "raw.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for row, (order, r, name, role) in zip(reader, schedule(docs, series), strict=True):
            assert row[:4] == [order, str(r), name, role]
            ns, rss, status, out, err = map(int, row[4:])
            mode = role.rstrip("2").split("-")[1]
            rc, stdout, stderr = env["cases"][name][mode]
            assert (status, out, err) == (rc, stdout[0], stderr[0])
            assert ns > 0 and rss >= 0
            groups.setdefault((order, r, name), {})[role] = (ns, rss)
    assert all(set(block) == set(ROLES) for block in groups.values())
    assert len(groups) == (240 if series == "pilot" else 960)
    return env, groups


def report(folder, series):
    env, groups = read(folder, series)
    print(series, env["revision"], len(groups) * len(ROLES))
    print("case cc check_us emit_us p25 ratio p75 check_AA emit_AA rss_check rss_emit")
    passed = True
    for name in documents():
        pair = [row for (_, _, k), row in groups.items() if k == name]
        for cc in nc.CC:
            a, b = [cc + "-" + key for key in MODES]

            def ratios(x, y):
                return [p[x][0] / p[y][0] for p in pair]

            q = quantiles(ratios(a, b), n=4, method="inclusive")
            controls = [median(ratios(key + "2", key)) for key in (a, b)]
            valid = q[1] < .90 and all(.90 <= t <= 1.10 for t in controls)
            if name in LARGE and not valid:
                passed = False
            wall = [median(p[key][0] for p in pair) / 1000 for key in (a, b)]
            mem = []
            for key in (a, b):
                values = [p[key][1] for p in pair if p[key][1]]
                mem.append(f"{median(values):g}/{len(values)}" if values else "-")
            print(name, cc, *(f"{v:.2f}" for v in wall),
                  *(f"{v:.5f}" for v in q + controls), *mem)
    print("large", "pilot only" if series == "pilot" else passed)
    return env


def compare(directory):
    x, y = [report(directory / s, s) for s in ("first", "second")]
    for field in ("base", "revision", "cpu", "platform", "cc", "python", "meter", "cases"):
        assert x[field] == y[field], field
    for role in (r for r in ROLES if not r.endswith("2")):
        assert x["binaries"][role]["file"] == y["binaries"][role]["file"]
    print("matched manifests")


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
        compare(args.directory)
