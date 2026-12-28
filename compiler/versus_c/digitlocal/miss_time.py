"""Direct pairs to both C views and each established form of the closed prefix."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import local_time as trial
from local_time import rt, wide, ir01
import miss_scan
import record_ref
from replay import instrumented

ROOT = trial.ROOT / "miss"
DRIVER = trial.ROOT / "grid.c"
SEEDS = (201797, 201798)
REFS = ("c", "record")
MODES = (*REFS, "window", "mask", "local", "miss")
PAIRS = (
    ("miss", "local"), ("miss", "mask"), ("miss", "window"),
    ("miss", "c"), ("miss", "record"), ("record", "c"),
    ("local", "record"), ("local", "c"), ("c", "c"),
    ("record", "record"), ("local", "local"), ("miss", "miss"),
)
BUILD = rt.build


def sources():
    apps = trial.sources()
    return {(task, mode): record_ref.source(task) if mode == "record" else
            trial.PROGRAMS[task] if mode == "miss" else apps[task, mode]
            for task in rt.TASKS for mode in MODES}


def generate(source, mode):
    if mode == "record":
        return source, None
    if mode != "miss":
        return trial.generate(source, mode)
    task, = [t for t, text in trial.PROGRAMS.items() if text == source]
    with miss_scan.compiler(mode):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        return comp.build(library=True) + wide.BRIDGE(task), comp.trace["work"]["digits"]


def identity(task, mode, source, code, trace):
    old = {"record": "c", "miss": "local"}.get(mode, mode)
    return dict(trial.identity(task, old, source, code, trace), mode=mode)


def expected(apps):
    generated = {key: generate(src, key[1]) for key, src in apps.items()}
    for task in rt.TASKS:
        window, trace = generated[task, "window"]
        for mode in ("mask", "local", "miss"):
            assert generated[task, mode][1] == trace
        miss_scan.check_scan(window, generated[task, "miss"][0])
        assert len({generated[task, mode][0] for mode in MODES}) == len(MODES)
    return {key: identity(*key, src, *generated[key]) for key, src in apps.items()}


def build(folder, *args, san, timed):
    row = BUILD(folder, *args, san=san, timed=timed)
    if san:
        instrumented(folder/"work.o", "solve" if row["mode"] in REFS else "fn_work")
        instrumented(folder/"driver.o", "main")
    return row


@contextmanager
def experiment():
    with trial.experiment(), patch.multiple(rt.native, DRIVER=DRIVER, REPS=128), patch.multiple(
        rt, compare=SimpleNamespace(ROOT=ROOT), MODES=MODES, PAIRS=PAIRS, SEEDS=SEEDS,
        sources=sources, generate=generate, identity=identity, expected_builds=expected, build=build,
    ):
        yield


if __name__ == "__main__":
    with experiment():
        rt.main()
