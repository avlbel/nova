"""Paired, isolated batch mapping for unique correct submissions, read-only by default."""
import argparse
from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.case import ARM, HERE, LANGS, digest
from trials.repair.native import build, invoke, source
from trials.repair.oracle import CONTROL, DOMAIN, expected
from trials.repair.score import ORDERS, candidates, efficiency, eligible, load_sessions
from versus_c.calls.measure import environment, read, write
from versus_c.goose.series import summarize

SEED, ROUNDS, REPS = 191213, 20, 256


def programs():
    variants = {"ref": ("c", CONTROL)}
    for seat, (leader, lang, body) in candidates().items():
        if seat == leader:
            variants[seat] = (lang, body)
    return variants


def samples():
    assert sys.byteorder == "little"
    data = list(DOMAIN)*8
    Random(SEED).shuffle(data)
    for order, xs in zip(ORDERS, (data, sorted(data)), strict=True):
        ys = list(map(expected, xs))
        row = dict(order=order, count=len(xs), inputs=sha256(array("Q", xs)).hexdigest(),
                   outputs=sha256(array("Q", ys)).hexdigest())
        yield order, (xs, ys, row)


def plan():
    rng = Random(SEED)
    keys = [(s, order) for s in programs() if s != "ref" for order in ORDERS]
    flips = {}
    for pair in keys:
        choices = [0, 1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[pair] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, (s, order) in enumerate(keys):
            yield i, j, s, order, flips[s, order][i]


def binaries(tmp, sanitize):
    apps, builds = {}, []
    items = list(programs().items())
    Random(SEED+1).shuffle(items)
    for s, (lang, body) in items:
        if sanitize and lang in ("rust", "go"):
            continue
        exe, item = build(tmp/s, lang, body, sanitize)
        builds.append(dict(id=s, lang=lang, **item, binary=sha256(exe.read_bytes()).hexdigest()))
        apps[s] = exe
        for xs in ([], [0], [911], [4095], [173]*137, list(DOMAIN)):
            assert invoke(exe, xs)[0] == list(map(expected, xs))
    return apps, builds


def bench(root, tmp):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = environment(cpu)
    env.update(seed=SEED, rounds=ROUNDS, reps=REPS, gomaxprocs=os.getenv("GOMAXPROCS"))
    env["versions"]["go"] = sp.check_output(["go", "version"], text=True).strip()
    inputs = dict(samples())
    apps, builds = binaries(tmp, False)
    rows = []
    for i, j, s, order, flip in plan():
        xs, ys, _ = inputs[order]
        for side in (flip, 1-flip):
            mode = (s if side else "ref")
            got, ns, peak = invoke(apps[mode], xs, REPS)
            assert got == ys
            rows.append(dict(round=i, position=j, id=s, order=order, mode=mode, ns=ns, peak_kib=peak))
    root.mkdir()
    write(root/"inputs.csv", [r for _, _, r in inputs.values()])
    write(root/"builds.csv", builds)
    write(root/"timing.csv", rows)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(root):
    load_sessions()
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["rounds"], env["reps"]) == (SEED, ROUNDS, REPS)
    assert read(root/"inputs.csv") == [{k:str(v) for k,v in r.items()} for _, (_,_,r) in samples()]
    apps = programs()
    builds = read(root/"builds.csv")
    assert sorted(r["id"] for r in builds) == sorted(apps)
    for r in builds:
        assert r["source"] == digest(source(*apps[r["id"]]))
        assert int(r["ns"]) > 0 and int(r["size"]) > 0
    data = read(root/"timing.csv")
    pairs, peaks = {}, {}
    idx = 0
    for i, j, s, order, flip in plan():
        ns = [0, 0]
        for side in (flip, 1-flip):
            row = data[idx]
            idx += 1
            mode = s if side else "ref"
            assert tuple(row[k] for k in ("round","position","id","order","mode")) == (
                str(i), str(j), s, order, mode)
            assert int(row["ns"]) > 0 and int(row["peak_kib"]) > 0
            ns[side] = int(row["ns"])
            peaks.setdefault((mode, order), []).append(int(row["peak_kib"]))
        pairs.setdefault((s,order), []).append((*ns, flip))
    assert idx == len(data)
    print("id lang order medians_ms paired_percent [Q1,Q3] wins AB BA halves peak_max_KiB")
    stats = {}
    for (s, order), obs in sorted(pairs.items()):
        assert len(obs) == ROUNDS and sum(f for _,_,f in obs) == ROUNDS//2
        ratio = median(y/x for x,y,_ in obs)
        peak = max(peaks[s, order])
        stats.setdefault(s, {})[order] = (ratio, peak)
        print(s, apps[s][0], order, summarize([(x/REPS/1e6,y/REPS/1e6,f) for x,y,f in obs]), peak)
    costs = read(HERE/"costs.csv")
    assert [r["seat"] for r in costs] == list(ARM)
    final = candidates()
    print("arm received sent correct tokens_per_correct n110 tokens_per_110 n125 tokens_per_125")
    for mode in LANGS:
        seats = [r for r in costs if ARM[r["seat"]] == mode]
        received, sent = (sum(int(r[k]) for r in seats) for k in ("received","sent"))
        totals = [int(r["total"]) for r in seats]
        assert sum(totals) == received+sent
        names = [r["seat"] for r in seats]
        ok = [s in final for s in names]
        result = [sum(ok), efficiency(totals, ok)]
        for threshold in (1.10, 1.25):
            passed = [s in final and eligible(True, stats[final[s][0]], threshold) for s in names]
            result.extend([sum(passed), efficiency(totals, passed)])
        print(mode, received, sent, *result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.run or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            if args.sanitize:
                print("sanitized", sorted(binaries(Path(tmp), True)[0]))
            else:
                bench(args.run, Path(tmp))
    if not args.sanitize:
        report(args.run or HERE)
