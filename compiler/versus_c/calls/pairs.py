"""Balanced adjacent comparisons on the primary input. Default: audit saved rows."""
import argparse
import json
import os
from pathlib import Path
from random import Random
import statistics as stats
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.calls.measure import MODES, build, environment, inputs, invoke, paired, read, write

SEED = 7906
COUNT = 32
REPS = 25


def comparisons():
    pairs = [(("repeat", m), ("same", m)) for m in ("nova", "c", "nova_clang")]
    pairs += [(("repeat", "c"), ("repeat", m)) for m in MODES if m != "c"]
    pairs.append((("different", "c"), ("different", "nova")))
    for task in ("repeat", "different"):
        pairs += [((task, "checked"), (task, "nova")), ((task, "c_clang"), (task, "nova_clang"))]
    return pairs


def plan():
    rng = Random(SEED)
    pairs = comparisons()
    flips = {}
    for pair in pairs:
        flags = [0, 1]*(COUNT//2)
        rng.shuffle(flags)
        flips[pair] = flags
    for i in range(COUNT):
        rng.shuffle(pairs)
        for j, pair in enumerate(pairs):
            yield i, j, pair, flips[pair][i]


def run(root, folder):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = environment(cpu)
    env.update(seed=SEED, rounds=COUNT, reps=REPS)
    data = next(inputs(folder))
    assert {k: str(v) for k, v in data.items()} == read(HERE/"inputs.csv")[0]
    builds, symbols, exes = build(folder)
    rows = []
    for i, j, pair, flip in plan():
        if j == 0:
            print("round", i+1, file=sys.stderr, flush=True)
        for side in (flip, 1-flip):
            task, mode = pair[side]
            ns, peak = invoke(exes[task, mode], folder/"random", data["count"], data[task], REPS)
            rows.append(dict(round=i, position=j, side="AB"[side], task=task, mode=mode,
                             reps=REPS, ns=ns, peak_kib=peak))
    root.mkdir()
    for name, items in (("results", rows), ("symbols", symbols), ("builds", builds)):
        write(root/(name+".csv"), items)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(root):
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["rounds"], env["reps"]) == (SEED, COUNT, REPS)
    same = read(HERE/"symbols.csv") == read(root/"symbols.csv")
    print("symbols match first run", same)
    data = read(root/"results.csv")
    assert len(data) == 2*COUNT*len(comparisons())
    rows = iter(data)
    scores = {p: ([], []) for p in comparisons()}
    for i, j, pair, flip in plan():
        for side in (flip, 1-flip):
            row = next(rows)
            assert (int(row["round"]), int(row["position"]), row["side"]) == (i, j, "AB"[side])
            assert (row["task"], row["mode"]) == pair[side]
            assert int(row["reps"]) == REPS and int(row["ns"]) > 0 and int(row["peak_kib"]) > 0
            scores[pair][side].append(int(row["ns"])/REPS/1e6)
    for (a, b), (base, test) in scores.items():
        changes = [100*(y/x-1) for x, y in zip(base, test, strict=True)]
        q, _, t = stats.quantiles(changes, n=4, method="inclusive")
        print("/".join(a), "/".join(b), f"{stats.median(base):.6f} {stats.median(test):.6f}",
              paired(base, test), f"IQR {t-q:.2f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="new directory for 32 rounds")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    if opts.run:
        with tempfile.TemporaryDirectory() as tmp:
            run(opts.run, Path(tmp))
    report(opts.run or HERE/"pairs")
