"""Measure standalone B4 profiles on identical sources, including their own."""

from argparse import ArgumentParser
import csv
from itertools import product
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

from counter_replay import BLOCK, REPLACEMENT
import driver_time as driver
import native_time as prior
from native_check import BASE, CC, HERE

PROFILES = ("owner", "counter")
SEEDS = {"pilot": 31800, "first": 31801, "second": 31802}
LARGE = (*prior.LARGE, "owner_src", "counter_src", "common_check")
ROLES = ["-".join(fields) for fields in product(PROFILES, CC, prior.MODES, ("1", "2"))]
ARCHIVE = HERE.parent / "versus_c/integration/counter_bench/kits.txt"


def documents():
    docs = prior.documents()
    for profile in PROFILES:
        with tempfile.TemporaryDirectory() as work:
            sp.run(["bash", "-euc", 'source "./${1}_sources.sh"; "${1}_sources" "$2"',
                    "sources", profile, work], cwd=HERE, check=True)
            docs[profile + "_src"] = (Path(work) / "generator.nova").read_bytes(), "ok"
            checker = (Path(work) / "check.nova").read_bytes(), "ok"
            assert docs.setdefault("common_check", checker) == checker
    parent = HERE.parent / "versus_c"
    docs["sensor"] = (parent / "integration/sensor.nova").read_bytes(), "ok"
    docs["stream"] = (parent / "stream/work.nova").read_bytes(), "ok"
    assert len(docs) == 20
    return docs


def schedule(names, series):
    rng = Random(SEEDS[series])
    tasks = []
    for block in range(1 if series == "pilot" else 16):
        orders = {name: rng.sample(ROLES, len(ROLES)) for name in names}
        for offset in range(len(ROLES)):
            for name in rng.sample(list(names), len(names)):
                order = orders[name]
                tasks.append((block * len(ROLES) + offset, name, order[offset:] + order[:offset]))
    for direction in ("ab", "ba"):
        for r, name, keys in tasks:
            for role in keys if direction == "ab" else reversed(keys):
                yield direction, r, name, role


def build(root):
    sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"],
           cwd=HERE, check=True)
    stats = {}
    for (profile, cc), digest in zip(product(PROFILES, CC), ARCHIVE.read_text().split(), strict=True):
        tag = profile + "_" + cc
        kit = root / tag
        start = perf_counter_ns()
        sp.run(["bash", "build_b4.sh", "--cc", cc, "--profile", profile, kit],
               cwd=HERE, check=True, timeout=300)
        elapsed = perf_counter_ns() - start
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
        assert prior.stamp((kit / "SHA256SUMS").read_bytes())[1] == digest
        stats[tag] = dict(build_ns=elapsed, manifest=digest)
        for mode, suffix in (("check", "-base"), ("emit", "-quiet")):
            stats[tag][mode] = prior.stamp((kit / mode).read_bytes())
            (root / (tag + suffix)).symlink_to(kit / mode)
    return stats


def point(root, name, role):
    profile, cc, mode, _ = role.split("-")
    key = profile + "_" + cc + ("-json" if mode == "emit" else "-base")
    return driver.sample(root, name, key)


def warmup(root, docs):
    expected, records = {}, {}
    for name, (raw, code) in docs.items():
        (root / name).write_bytes(raw)
        entry = records[name] = dict(input=prior.stamp(raw), code=code)
        for role in ROLES:
            profile, _, mode, _ = role.split("-")
            _, _, reply = point(root, name, role)
            prior.validate(raw, code, mode, reply)
            assert expected.setdefault((name, profile, mode), reply) == reply
            entry[profile + "-" + mode] = [reply[0], prior.stamp(reply[1]), prior.stamp(reply[2])]
        status, body, err = expected[name, "owner", "emit"]
        for profile in PROFILES:
            assert expected[name, profile, "check"] == (status, b"", err)
        changed, sites = BLOCK.subn(REPLACEMENT, body)
        assert expected[name, "counter", "emit"] == (status, changed, err)
        assert bool(sites) == (name in (*LARGE, "sensor", "stream"))
        entry["sites"] = sites
    return expected, records


def run(root, dest, series):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    rev = driver.revision(HERE)
    docs = documents()
    dest.mkdir()
    stats = build(root)
    expected, records = warmup(root, docs)
    env = dict(cpu=cpu, platform=platform.platform(), python=sys.version.split()[0],
               cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in CC],
               series=series, seed=SEEDS[series], revision=rev, base=BASE,
               binaries=stats, cases=records, meter=prior.stamp((root / "meter").read_bytes()))
    (dest / "manifest.json").write_text(json.dumps(env, indent=2) + "\n")
    with (dest / "raw.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(prior.FIELDS)
        for order, r, name, role in schedule(docs, series):
            ns, rss, reply = point(root, name, role)
            profile, _, mode, _ = role.split("-")
            assert ns > 0 and rss >= 0 and reply == expected[name, profile, mode], (name, role)
            writer.writerow((order, r, name, role, ns, rss, reply[0], len(reply[1]), len(reply[2])))
    assert driver.revision(HERE) == rev


def read(folder, series):
    env = json.loads((folder / "manifest.json").read_text())
    assert (env["base"], env["series"], env["seed"]) == (BASE, series, SEEDS[series])
    assert len(env["cpu"]) == 1
    assert [env["binaries"][p + "_" + c]["manifest"] for p, c in product(PROFILES, CC)] == (
        ARCHIVE.read_text().split())
    docs = documents()
    assert env["cases"].keys() == docs.keys()
    for name, (raw, code) in docs.items():
        entry = env["cases"][name]
        assert entry["input"] == prior.stamp(raw) and entry["code"] == code
        assert bool(entry["sites"]) == (name in (*LARGE, "sensor", "stream"))
        for profile, mode in product(PROFILES, prior.MODES):
            status, out, err = entry[profile + "-" + mode]
            assert status == (0 if code == "ok" else 2)
            assert bool(out[0]) == (mode == "emit" and status == 0)
            assert bool(err[0]) == bool(status) and err == entry["owner-check"][2]
    groups = {}
    with (folder / "raw.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == prior.FIELDS
        for row, key in zip(reader, schedule(docs, series), strict=True):
            direction, r, name, role = key
            assert row[:4] == [direction, str(r), name, role]
            ns, rss, status, out, err = map(int, row[4:])
            p, _, m, _ = role.split("-")
            rc, stdout, stderr = env["cases"][name][p + "-" + m]
            assert (status, out, err) == (rc, stdout[0], stderr[0])
            assert ns > 0 and rss >= 0
            groups.setdefault((direction, r, name), {})[role] = (ns, rss)
    assert all(set(block) == set(ROLES) for block in groups.values())
    assert len(groups) == (640 if series == "pilot" else 10240)
    return env, groups


def report(folder, series):
    env, groups = read(folder, series)
    print(series, env["revision"], len(groups) * len(ROLES))
    print("case cc cmd owner_us counter_us p25 ratio p75 OC CO owner_AA counter_AA rss_o rss_c")
    passed = True
    for name, cc, mode in product(env["cases"], CC, prior.MODES):
        pair = [row for (_, _, k), row in groups.items() if k == name]
        a, b = [f"{profile}-{cc}-{mode}-1" for profile in PROFILES]
        ratios = [p[b][0] / p[a][0] for p in pair]
        q = quantiles(ratios, n=4, method="inclusive")
        first = [list(p).index(a) < list(p).index(b) for p in pair]
        assert sum(first) * 2 == len(pair)
        orders = [median(t for t, f in zip(ratios, first) if f == flag) for flag in (True, False)]
        controls = [median(p[key[:-1] + "2"][0] / p[key][0] for p in pair) for key in (a, b)]
        valid = q[1] <= 1.05 and max(orders) <= 1.10 and all(.95 <= t <= 1.05 for t in controls)
        if name in LARGE and not valid:
            passed = False
        wall = [median(p[key][0] for p in pair) / 1000 for key in (a, b)]
        mem = []
        for key in (a, b):
            values = [p[key][1] for p in pair if p[key][1]]
            mem.append(f"{median(values):g}/{len(values)}" if values else "-")
        print(name, cc, mode, *(f"{v:.2f}" for v in wall),
              *(f"{v:.7f}" for v in q + orders + controls), *mem)
    print("large", "pilot only" if series == "pilot" else passed)
    return env


def compare(directory):
    x, y = [report(directory / s, s) for s in ("first", "second")]
    for field in ("base", "revision", "cpu", "platform", "cc", "python", "meter", "cases"):
        assert x[field] == y[field], field
    for data in (x, y):
        for info in data["binaries"].values():
            assert info.pop("build_ns") > 0
    assert x["binaries"] == y["binaries"]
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
