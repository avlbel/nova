"""Wallet A/A. Add child CPU and context switches to the wait4 log only."""
from argparse import ArgumentParser
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "repeat"))
import meter as r

b, bench, tail = r.b, r.bench, r.tail
SEEDS = 30121, 30122
COUNT, WINDOW = 96, 8
BLOCKS = 0, 5
MEASURES = "ns wall kib user_us system_us nvcsw nivcsw".split()
WARM = [*tail.WARM, *MEASURES[3:]]
PAIR = [*tail.PAIR, *(side + "_" + f for f in MEASURES[3:] for side in "ab")]


def keys():
    return list(product(b.tasks, b.CC, BLOCKS, r.score.C))


def schedule(seed):
    """One visit per group per round, four AB and four BA in each window."""
    assert seed in SEEDS and COUNT % WINDOW == 0 and WINDOW % 2 == 0
    rng = Random(seed)
    groups = [(t, cc, k, p, n, n) for t, cc, k, n in keys() for p in bench.PARTS]
    for start in range(0, COUNT, WINDOW):
        orders = {}
        for group in groups:
            orders[group] = ["AB", "BA"] * (WINDOW // 2)
            rng.shuffle(orders[group])
        for offset in range(WINDOW):
            rng.shuffle(groups)
            for group in groups:
                yield seed, start + offset, *group, orders[group][offset]


def stamps():
    old = r.binaries(r.OLD / "timings", b.SEEDS)
    repeated = r.binaries(r.HERE / "data/timings", r.SEEDS)
    assert old == repeated and len(old) == 144
    return {key: old[key] for key in keys()}


def meter_source():
    """Only change the parent after the fork-to-wait4 clock has stopped."""
    src = (r.HERE.parents[2] / "bootstrap/driver_meter.c").read_text()
    old = r'''assert(f && fprintf(f, "%lld %ld\n", elapsed, usage.ru_maxrss) > 0);'''
    new = r'''long long user = 1000000LL * usage.ru_utime.tv_sec + usage.ru_utime.tv_usec;
    long long system_time = 1000000LL * usage.ru_stime.tv_sec + usage.ru_stime.tv_usec;
    assert(f && fprintf(f, "%lld %ld %lld %lld %ld %ld\n", elapsed, usage.ru_maxrss,
                        user, system_time, usage.ru_nvcsw, usage.ru_nivcsw) > 0);'''
    assert src.count(old) == 1 and src.index("elapsed = now() - start") < src.index(old)
    return src.replace(old, new).encode()


def validate(values):
    ns, wall, kib, user, system, voluntary, involuntary = values
    assert 0 < ns <= wall and kib >= 0
    assert min(user, system, voluntary, involuntary) >= 0 and user + system > 0
    return ns, wall, kib, user, system, voluntary, involuntary


def sample(tool, exe, fixture):
    path, truth = fixture
    log = tool.parent / "usage"
    with path.open("rb") as src, (tool.parent / "result").open("w+b") as output:
        p = sp.run([tool, log, exe], stdin=src, stdout=output, stderr=sp.PIPE)
        assert not p.returncode and not p.stderr, (exe.name, p.returncode, p.stderr[:300])
        output.seek(0)
        prefix = output.read(8)
        assert len(prefix) == 8 and output.read() == truth, (exe.name, path.name)
    return validate((int.from_bytes(prefix, "little"), *map(int, log.read_text().split())))


def warm(folder, seed, tool, exes, fixtures):
    rows = []
    for (t, cc, k, n), exe in exes.items():
        for p in bench.PARTS:
            values = sample(tool, exe, fixtures[t, k, p])
            rows.append(dict(zip(WARM, (t, cc, k, n, p, seed, *values), strict=True)))
    b.save_csv(folder / f"warm-{seed}.csv", rows)


def measure(dest, vectors):
    assert os.sched_getaffinity(0) == {0}, "use taskset -c 0"
    assert SEEDS == (30121, 30122) and (COUNT, WINDOW) == (96, 8)
    expected = stamps()
    assert len(expected) == 16
    refs = b.reference(r.HERE / "checks")
    for key in expected:
        assert all(str(refs[key][f]) == expected[key][f] for f in b.m.FIELDS)
    env = b.m.p.build_cost.environment()
    baseline = json.loads((r.HERE / "data/timings/env.json").read_text())
    assert all(env[k] == baseline[k] for k in env if k != "revision")
    # Keep the original suite flags for replay. Only Nova uses -DNOVA_CAP.
    env["c_flags"] = ["-std=c11", *b.m.p.wallet_lab.FAST]
    source = meter_source()
    dest.mkdir()
    events = []
    start = bench.stamp()
    with TemporaryDirectory() as shared:
        fixtures = r.fixtures_checked(vectors, Path(shared), refs)
        files = b.m.p.speed.inputs()
        for seed in SEEDS:
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                tool = root / "meter"
                sp.run(["gcc", "-std=c11", "-O2", "-x", "c", "-", "-o", tool],
                       input=source, check=True)
                with patch.object(b, "keys", keys):
                    exes = r.compile_all(dest, root, seed, files, expected)
                assert list(exes) == keys()
                built = bench.stamp()
                warm(dest, seed, tool, exes, fixtures)
                warmed = bench.stamp()
                with patch.object(bench, "sample", sample), patch.object(tail, "PAIR", PAIR):
                    r.pairs(dest, seed, tool, exes, fixtures, schedule)
                events.append(dict(seed=seed, built=built, warmed=warmed, finished=bench.stamp()))
    r.save_meta(dest, dict(env, start=start, end=bench.stamp(), meter=bench.digest(source),
                           events=events))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("vectors", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    measure(args.dest, args.vectors)
