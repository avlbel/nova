"""Checked increments on the previous inputs and stable partitions by the guard."""

from argparse import ArgumentParser
from dataclasses import dataclass
from functools import cache, partial
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import keys
from ir_check import emit_flags
from mixed import Case, HERE, MAX, PEERS, ROOT, Study, invoke
import owner_bench as prior
from versus_c.calls.measure import read
from versus_c.residue.kernels import digest

sys.path.insert(0, str(ROOT / "bootstrap"))
from counter_replay import BLOCK, REPLACEMENT

PAIRS = (("c", "c"), ("owner", "owner"), ("counter", "counter"))
PAIRS += tuple(("c", m) for m in ("two", "base", "ir", "owner", "counter", "count", "fused", *PEERS))
PAIRS += (("owner", "counter"), ("count", "counter"), ("ir", "count"), ("owner", "fused"))
FLAGS = {"count": ["--opt-ir", "--ir-count"],
         "fused": ["--opt-ir", "--ir-count", "--ir-sum", "--ir-fusion", "stream"]}


def driver():
    text = keys.DRIVER.decode()
    for old, new in (
        ("static void fill(", """static size_t bucket(size_t x, size_t order) {
    if (order==4) return (3*(x%1009)+7)>1700;
    if (order==5) return (x%251)>=100;
    return x%251;
}

static void fill("""),
        ("backup[i]%251+1", "bucket(backup[i], order)+1"),
        ("order==2 ? offsets[backup[i]%251]++", "(order==2 || order>=4) ? offsets[bucket(backup[i], order)]++"),
        ("h[1]>3", "h[1]>5"),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    return text.encode()


@cache
def partition(case, n, seed):
    data = []
    state = seed
    for _ in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        data.append(state)
    if case == "sensor":
        # 3 * residue + 7 > 1700 iff the residue is at least 565.
        data.sort(key=lambda x: x % 1009 >= 565)
        values = [3 * (x % 1009) + 7 for x in data]
        score = sum(values) + sum(x > 1700 for x in values)
        assert score == prior.calibrate.sample(1009, n, 0, seed)[1][0]
        order = 4
    else:
        assert case == "stream"
        data.sort(key=lambda x: x % 251 >= 100)
        high = count = rolling = 0
        for x in data:
            value = x % 251
            high = max(high, value)
            count += value >= 100
            rolling = (rolling * 31 + value) % 1000003
        score = high + count + rolling
        order = 5
    checksum = sum(i * x for i, x in enumerate(data, 1)) & MAX
    return [n, order, seed, checksum], [score, MAX, MAX, MAX]


def validate(case, check, exe, kernel):
    check(exe, kernel)
    for n in (0, 1, 2, 31, 32, 257, 1024, 8191, 1000000):
        xs, expected = partition(case, n, MAX >> 32)
        assert invoke(exe, xs, 2)[0] == expected


@dataclass(frozen=True)
class Nova(prior.Nova):
    def generate(self):
        if self.mode == "counter":
            return prior.Nova(self.path, self.bridge, "owner", self.kit).generate()
        return emit_flags(self.path, FLAGS[self.mode]) + self.bridge


def check_ir(name, app):
    flags = FLAGS[app.mode]
    cmd = [sys.executable, "-S", ROOT / "nova01.py", "--library", "--inspect", "--compact-json",
           *flags, app.path]
    result = json.loads(sp.check_output(cmd, timeout=30))
    info = next(iter(result.values()))["ir"]
    assert info["count_sites"] == (["14:40"] if name == "sensor" else ["15:37"])
    if app.mode == "fused":
        assert info["fusion"]["applied"]
        assert info["sum_bounds"] == ([{"site": "13:17", "upper": 3031}] if name == "sensor" else [])


def suite(kits):
    owners, counters = kits[:2], kits[2:]
    base = prior.suite(owners)
    samples = list(base.inputs())
    assert [{k: str(v) for k, v in r.items()} for r in samples] == read(HERE / "owner_bench/inputs.csv")
    for kit in counters:
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
    cases = {}
    for name, old in base.cases.items():
        apps = dict(old.kernels)
        owner = apps["owner"]
        for mode in FLAGS:
            apps[mode] = Nova(owner.path, owner.bridge, mode, counters[0])
            check_ir(name, apps[mode])
        changed = [Nova(owner.path, owner.bridge, "counter", kit) for kit in counters]
        code = changed[0].generate().encode()
        assert code == changed[1].generate().encode()
        assert BLOCK.subn(REPLACEMENT, owner.generate().encode()) == (code, 1)
        apps["counter"] = changed[0]
        data = dict(old.samples)
        for n, reps in keys.SIZES.items():
            data[f"{n}-partition"] = (*partition(name, n, 61), reps)
        cases[name] = Case(apps, data, PAIRS, partial(validate, name, old.verify))
    study = Study(cases, 315027, 96, driver())
    assert sum(1 for _ in study.schedule()) == 110592
    return study


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=4)
    action = opt.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--run", type=Path)
    action.add_argument("--match", type=Path)
    action.add_argument("--report", type=Path)
    args = opt.parse_args()
    if args.run and args.run.exists():
        opt.error("choose a new output directory")
    os.environ.update(GOFLAGS="-trimpath", GOMAXPROCS="2")
    kits = [p.resolve() for p in args.kits]
    study = suite(kits)
    if args.report:
        study.report(args.report)
        return
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work), args.sanitize)
        assert len(paths) == len(builds) == (40 if args.sanitize else 48)
        if args.sanitize:
            for path in paths.values():
                data = path.read_bytes()
                assert b"__asan_" in data and b"__ubsan_" in data
        kit_ids = [digest((p / "SHA256SUMS").read_bytes()) for p in kits]
        if args.run:
            study.run(args.run, paths, builds)
            with (args.run / "kits.txt").open("x") as dest:
                print(*kit_ids, sep="\n", file=dest)
        if args.match:
            prior.match(args.match, builds)
            assert (args.match / "kits.txt").read_text().splitlines() == kit_ids
            study.replay(args.match)
            prior.negative(study, args.match)


if __name__ == "__main__":
    main()
