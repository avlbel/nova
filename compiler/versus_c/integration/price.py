"""Interleaved in-process generation and a fresh CLI process, never native timing."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.calls.measure import read, write
from versus_c.integration.audit import build, digest
from versus_c.integration.mixed import SOURCE, TREE, REPORT, ROOT, HERE, emit
from versus_c.pipeline.report import ratios

ROUNDS = 60
SEED = 201245
COPIES = 5
MODES = ("base", "ir", "both")
TASKS = {
    "mixed": SOURCE,
    "tree": TREE,
    "report": REPORT,
    "queue": (ROOT / "queue/entity/access/bind1.nova").read_text(),
    "refusal": "fn identity(x: usize) -> usize { return x }",
}


def generate(src, mode):
    return build(src, mode != "ir", mode != "base")[1]


def schedule():
    rng = Random(SEED)
    todo = [(key, mode) for key in (*TASKS, "cli") for mode in MODES]
    occurs = {key: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for key in todo}
    for i in range(ROUNDS):
        for key, mode in rng.sample(todo, len(todo)):
            yield dict(pair=i, task=key, first=mode, flip=occurs[key, mode][i])


def audit():
    return {
        key: {
            mode: dict(hash=digest(code), size=len(code.encode()))
            for mode in MODES
            for code in (generate(src, mode),)
        }
        for key, src in TASKS.items()
    }


def collect(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    manifest = audit()
    env = dict(rounds=ROUNDS, copies=COPIES, seed=SEED, python=platform.python_version(), cpu=0)
    for name, value in (("audit", manifest), ("env", env)):
        (folder / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    rows = []
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "work.nova"
        path.write_text(SOURCE)
        for plan in schedule():
            cli = plan["task"] == "cli"
            task = "mixed" if cli else plan["task"]
            text = TASKS[task]
            elapsed = [0, 0]
            for side in (plan["flip"], 1 - plan["flip"]):
                mode = "both" if side else plan["first"]
                gc.collect()
                start = perf_counter_ns()
                if cli:
                    code = emit(path, mode)
                else:
                    for _ in range(COPIES):
                        code = generate(text, mode)
                elapsed[side] = perf_counter_ns() - start
                assert digest(code) == manifest[task][mode]["hash"]
            rows.append(dict(plan, left=elapsed[0], right=elapsed[1]))
    write(folder / "pairs.csv", rows)


def report(folder):
    meta = json.loads((folder / "env.json").read_text())
    assert (meta["rounds"], meta["copies"], meta["seed"], meta["cpu"]) == (ROUNDS, COPIES, SEED, 0)
    data = audit()
    assert data == json.loads((folder / "audit.json").read_text())
    groups = {}
    for expected, row in zip(schedule(), read(folder / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in expected.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        groups.setdefault((row["task"], row["first"]), []).append((x, y, int(row["flip"])))
    print("task first ms_left ms_both delta first_half second_half BA AB bytes_left bytes_both")
    for (task, mode), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        scale = 1e6 * (1 if task == "cli" else COPIES)
        sizes = data["mixed" if task == "cli" else task]
        print(
            task,
            mode,
            *(round(median(r[k] for r in rows) / scale, 4) for k in (0, 1)),
            *(round(100 * (q - 1), 2) for q in ratios(rows)),
            sizes[mode]["size"],
            sizes["both"]["size"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new:
        collect(args.new)
    report(args.new or HERE / "price")
