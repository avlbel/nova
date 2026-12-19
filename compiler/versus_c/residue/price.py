"""Measure parser, analysis and C emitter in-process, without running a native compiler."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.calls.measure import read, write
from versus_c.goose.series import summarize
from versus_c.residue.kernels import HERE, digest, primary
from versus_c.residue.lower import Experiment
from versus_c.residue.verdict import ratio

SEED, ROUNDS = 191236, 24
OPTIONS = {
    "base": None,
    "idle": {},
    "offset": dict(select="offset"),
    "united": dict(select="offset", affine="combine"),
}
PAIRS = (
    ("base", "base"),
    ("base", "idle"),
    ("base", "offset"),
    ("base", "united"),
    ("idle", "united"),
)
COPIES = {"corpus": 1, "B": 32}


def sources():
    files = {}
    for row in read(HERE / "corpus.csv"):
        if row["accepted"] == "1":
            raw = (HERE.parents[1] / row["file"]).read_bytes()
            assert digest(raw) == row["source"]
            files[row["file"]] = raw.decode()
    assert len(files) == 42
    return {"corpus": files, "B": {"module": primary()["base"].text}}


def schedule():
    rng = Random(SEED)
    keys = [(case, a, b) for case in COPIES for a, b in PAIRS]
    flips = {}
    for key in keys:
        choices = [0, 1] * (ROUNDS // 2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for pos, (case, a, b) in enumerate(keys):
            yield dict(round=i, position=pos, case=case, a=a, b=b, flip=flips[case, a, b][i])


def compile_all(texts, options):
    if options is None:
        return [Compiler(src).build(True) for src in texts]
    return [Experiment(src, **options).build(True) for src in texts]


def prepare():
    outputs = {}
    manifest = []
    tasks = sources()
    for case, files in tasks.items():
        for mode, options in OPTIONS.items():
            output = compile_all(files.values(), options)
            if mode == "idle":
                assert output == outputs[case, "base"]
            for name, text in zip(files, output, strict=True):
                manifest.append(
                    dict(
                        case=case,
                        file=name,
                        mode=mode,
                        source=digest(files[name].encode()),
                        generated=digest(text.encode()),
                        bytes=len(text.encode()),
                    )
                )
            outputs[case, mode] = output
    return tasks, outputs, manifest


def run(root):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    tasks, expected, manifest = prepare()
    batches = {case: list(files.values()) * COPIES[case] for case, files in tasks.items()}
    for key, texts in expected.items():
        assert compile_all(batches[key[0]], OPTIONS[key[1]]) == texts * COPIES[key[0]]
    rows = []
    for row in schedule():
        t = [0, 0]
        case = row["case"]
        for i in (row["flip"], 1 - row["flip"]):
            mode = row["ab"[i]]
            options = OPTIONS[mode]
            texts = batches[case]
            gc.collect()
            start = perf_counter_ns()
            result = compile_all(texts, options)
            t[i] = perf_counter_ns() - start
            assert result == expected[case, mode] * COPIES[case]
            del result
        rows.append(dict(row, ns_a=t[0], ns_b=t[1]))
    root.mkdir()
    write(root / "timing.csv", rows)
    write(root / "outputs.csv", manifest)
    env = dict(
        cpu=cpu,
        os=platform.platform(),
        python=platform.python_version(),
        copies=COPIES,
        seed=SEED,
        rounds=ROUNDS,
        gc=gc.isenabled(),
    )
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")


def report(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"]) == (SEED, ROUNDS, COPIES)
    _, _, manifest = prepare()
    assert read(root / "outputs.csv") == [{k: str(v) for k, v in row.items()} for row in manifest]
    groups = {}
    for r, plan in zip(read(root / "timing.csv"), schedule(), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["ns_a"]), int(r["ns_b"])
        assert min(x, y) > 0
        groups.setdefault((r["case"], r["a"], r["b"]), []).append((x, y, plan["flip"]))
    print("case a b ms_a ms_b delta [Q1,Q3] wins AB BA halves above_5%")
    for (case, a, b), rows in sorted(groups.items()):
        factor = 1e6 * COPIES[case]
        half = ROUNDS // 2
        parts = (rows[:half], rows[half:], [r for r in rows if r[2]], [r for r in rows if not r[2]])
        expensive = ratio(rows) > 1.05 and all(ratio(group) > 1 for group in parts)
        print(case, a, b, summarize([(x / factor, y / factor, f) for x, y, f in rows]), expensive)
    for case in COPIES:
        print(
            case,
            "idle/base > united/idle",
            ratio(groups[case, "base", "idle"]) > ratio(groups[case, "idle", "united"]),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run:
        run(args.run)
    report(args.run or HERE / "price")
