"""Price of the four digit scans. Paired generation and separate object emission."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from unittest.mock import patch

import local_time as trial
import price
from price import digest

SEEDS = (201793, 201794)
# The shared scheduler calls the baseline "base".
MODES = {"base": "window", "mask": "mask", "branch": "branch", "local": "local"}
ROOT = trial.ROOT / "cost"
MODULES = tuple(price.modules())


def compiler(variant):
    return trial.scan.compiler(MODES[variant])


def prepare():
    rows, manifest = {}, []
    for task, kind, src in MODULES:
        for variant in MODES:
            with compiler(variant):
                code, facts = price.emit(src)
            expected = kind in ("original", "padded")
            assert facts["applied"] == expected
            if expected:
                assert facts["variant"] == "window" and facts["fallback"] == "checked"
                if kind == "padded":
                    assert (code, facts) == rows[task, "original", variant][1:]
            else:
                assert facts["reason"] == ("power of two" if kind == "power" else "same radix")
            if variant != "base":
                old = rows[task, kind, "base"]
                assert old[2] == facts and (old[1] != code) == expected
            rows[task, kind, variant] = (src, code, facts)
            manifest.append(dict(task=task, kind=kind, variant=variant, source=digest(src),
                                 code=digest(code), size=len(code.encode()), decision=facts))
    return rows, manifest


@contextmanager
def costs():
    with patch.multiple(price, SEEDS=SEEDS, VARIANTS=tuple(MODES), prepare=prepare,
                        compare=SimpleNamespace(compiler=compiler)):
        yield


def report(grouped):
    print("phase task kind mode ratio cpu AB BA window_ms app_ms")
    for key, pairs in sorted(grouped.items()):
        phase, task, kind, variant = key
        wall, cpu = (median(p[i] for p in pairs) for i in (0, 1))
        sides = (median(p[0] for p in pairs if p[2] == side) for side in (0, 1))
        times = (median(p[i] for p in pairs)/1e6/(price.COPIES if phase == "generate" else 1)
                 for i in (3, 4))
        note = ("noise" if not .95 <= wall <= 1.05 else "control") if variant == "base" else (
            "over" if wall > 1.10 else "ok")
        print(phase, task, kind, MODES[variant], *(f"{v:.5f}" for v in (wall, cpu, *sides, *times)), note)


def audit(target, root):
    objects = None
    previous = None
    for folder, seed, runtime_seed in zip(("first", "repeat"), SEEDS, trial.SEEDS, strict=True):
        with costs():
            env, grouped = price.replay(target / folder, seed)
        with trial.experiment():
            machine, builds, _ = trial.rt.replay(root / folder, runtime_seed)
        assert env["machine"] == machine
        assert previous is None or machine == previous, "machine mismatch"
        previous = machine
        expected = {f"{cc}:{task}:{v}": builds[cc, task, mode]["object_hash"]
                    for cc in trial.rt.CC for task in trial.rt.TASKS for v, mode in MODES.items()}
        assert env["objects_sha"] == expected and (objects is None or objects == expected)
        objects = expected
        print("seed", seed)
        for cc in trial.rt.CC:
            for task in trial.rt.TASKS:
                print("object_text", cc, task,
                      *(f"{mode}={builds[cc, task, mode]['object_text']}" for mode in MODES.values()))
        report(grouped)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--runtime", type=Path, default=trial.ROOT)
    p.add_argument("--new", type=Path)
    p.add_argument("--second", action="store_true")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        p.error("keep assertions, use --second with --new, choose a fresh path")
    if args.new:
        with costs():
            seed = SEEDS[args.second]
            price.collect(args.new, seed)
            report(price.replay(args.new, seed)[1])
    else:
        audit(args.root, args.runtime)
