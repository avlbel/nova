"""Rebuild frozen compiler revisions in separate processes and time exact C output."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tarfile
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.integration.price import TASKS, ROUNDS, COPIES, HERE, ROOT
from versus_c.calls.measure import read, write
from versus_c.pipeline.report import ratios

SEED = 201246
REVISIONS = {"initial": "036f323", "live": "6af9ade", "once": "50989e7"}
CONTRASTS = (
    ("initial.both", "live.both"),
    ("live.both", "once.both"),
    ("initial.both", "once.both"),
    ("initial.base", "once.base"),
    ("initial.ir", "once.both"),
    ("once.ir", "once.both"),
    ("once.both", "once.both"),
)
COLD = (("initial.both", "once.both"), ("initial.base", "once.base"), ("once.both", "once.both"))
# Import the frozen compiler from its own working directory. Keep IPC,
# collection before each batch and output verification outside the timer.
WORKER = """
import sys,json,gc
from time import perf_counter_ns
from hashlib import sha256
from nova01 import Compiler
from ir01 import optimize
for line in sys.stdin:
    text,mode,count=json.loads(line)
    gc.collect()
    start=perf_counter_ns()
    for _ in range(count):
        c=Compiler(text) if mode=='base' else optimize(text,compact=mode=='both')[0]
        code=c.build(True)
    elapsed=perf_counter_ns()-start
    print(elapsed,sha256(code.encode()).hexdigest(),flush=True)
"""


def schedule():
    rng = Random(SEED)
    keys = [(name, a, b) for name in TASKS for a, b in CONTRASTS] + [("cli", a, b) for a, b in COLD]
    bits = {k: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for k in keys}
    for i in range(ROUNDS):
        for task, a, b in rng.sample(keys, len(keys)):
            yield dict(pair=i, task=task, a=a, b=b, flip=bits[task, a, b][i])


def checkout(where, rev):
    where.mkdir()
    raw = sp.check_output(
        ["git", "archive", rev, ":(glob)compiler/*.py", ":(glob)compiler/*.h"], cwd=ROOT.parent
    )
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for entry in archive:
            if entry.isfile():
                target = where / Path(entry.name).name
                assert not target.exists()
                target.write_bytes(archive.extractfile(entry).read())


def collect(root):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    hashes = json.loads((HERE / "price/audit.json").read_text())
    meta = dict(
        seed=SEED,
        rounds=ROUNDS,
        copies=COPIES,
        python=platform.python_version(),
        revisions=REVISIONS,
    )
    (root / "env.json").write_text(json.dumps(meta, indent=2) + "\n")
    env = dict(os.environ, PYTHONPATH="", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    rows = []
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        path = Path(work) / "mixed.nova"
        path.write_text(TASKS["mixed"])
        children = {}
        for name, rev in REVISIONS.items():
            where = Path(work) / name
            checkout(where, rev)
            p = sp.Popen(
                [sys.executable, "-S", "-c", WORKER],
                cwd=where,
                env=env,
                stdin=sp.PIPE,
                stdout=sp.PIPE,
                text=True,
            )
            stack.enter_context(p)
            children[name] = p
        for plan in schedule():
            result = [None, None]
            for side in (plan["flip"], 1 - plan["flip"]):
                name, mode = plan["ab"[side]].split(".")
                task = plan["task"]
                if task == "cli":
                    task = "mixed"
                    options = ["--opt-ir"] if mode == "both" else []
                    cmd = [
                        sys.executable,
                        "-S",
                        "nova01.py",
                        "--library",
                        "--emit-c",
                        *options,
                        path,
                    ]
                    where = Path(work) / name
                    start = perf_counter_ns()
                    out = sp.check_output(cmd, cwd=where, env=env, timeout=30)
                    elapsed = perf_counter_ns() - start
                    digest = sha256(out).hexdigest()
                else:
                    p = children[name]
                    print(json.dumps([TASKS[task], mode, COPIES]), file=p.stdin, flush=True)
                    elapsed, digest = p.stdout.readline().split()
                assert digest == hashes[task][mode]["hash"], (plan, name, mode)
                result[side] = int(elapsed)
            rows.append(dict(plan, left=result[0], right=result[1]))
        for p in children.values():
            p.stdin.close()
            assert p.wait(timeout=10) == 0
    write(root / "pairs.csv", rows)


def report(root):
    meta = json.loads((root / "env.json").read_text())
    assert (meta["seed"], meta["rounds"], meta["copies"], meta["revisions"]) == (
        SEED,
        ROUNDS,
        COPIES,
        REVISIONS,
    )
    groups = {}
    for plan, row in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(str(v) == row[k] for k, v in plan.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        groups.setdefault((row["task"], row["a"], row["b"]), []).append((x, y, plan["flip"]))
    print("task a b ms_a ms_b delta first_half second_half BA AB")
    for (task, a, b), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        scale = 1e6 * (1 if task == "cli" else COPIES)
        print(
            task,
            a,
            b,
            *(round(median(r[k] for r in rows) / scale, 4) for k in (0, 1)),
            *(round(100 * (q - 1), 2) for q in ratios(rows)),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new)
    report(args.new or HERE / "stages")
