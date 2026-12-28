"""One randomized schedule for both counter types and both forms of selection."""
from contextlib import contextmanager
from unittest.mock import patch

import local_scan as scan
import wide
from wide import rt
from cases import digest, stamp
import ir01

ROOT = scan.ROOT
SEEDS = (201791, 201792)
MODES = ("c", "wide", *scan.MODES)
PAIRS = (
    ("local", "window"), ("local", "mask"), ("local", "branch"),
    ("local", "c"), ("local", "wide"), ("branch", "window"),
    ("branch", "c"), ("mask", "window"), ("c", "c"),
    ("window", "window"), ("local", "local"),
)
PROGRAMS = scan.compare.sources()


def sources():
    base = wide.sources()
    return {(task, mode): base[task, mode] if mode in ("c", "wide") else source
            for task, source in PROGRAMS.items() for mode in MODES}


def generate(source, mode):
    if mode in ("c", "wide"):
        return source, None
    task, = [name for name, text in PROGRAMS.items() if text == source]
    with scan.compiler(mode):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        return comp.build(library=True) + wide.BRIDGE(task), comp.trace["work"]["digits"]


def identity(task, mode, source, code, trace):
    if mode in ("c", "wide"):
        return wide.identity(task, mode, source, code, trace)
    assert mode in scan.MODES and trace["applied"] and trace["variant"] == "window"
    assert code.endswith(wide.BRIDGE(task)) and trace["fallback"] == "checked"
    return dict(task=task, mode=mode, decision="window", trace=stamp(trace),
                source=digest(source), unit=digest(code), emitted=digest(code),
                c_bytes=len(code.encode()))


def expected(apps):
    rows = {key: identity(*key, src, *generate(src, key[1])) for key, src in apps.items()}
    for task in rt.TASKS:
        variants = [rows[task, mode] for mode in scan.MODES]
        assert len({(r["source"], r["trace"]) for r in variants}) == 1
        assert len({rows[task, mode]["unit"] for mode in MODES}) == len(MODES)
    return rows


@contextmanager
def experiment():
    # As in the width control, generate() returns complete units including the bridge.
    with patch.object(rt.native, "bridge", lambda task: ""), patch.multiple(
        rt, compare=scan, MODES=MODES, PAIRS=PAIRS, SEEDS=SEEDS, sources=sources,
        generate=generate, identity=identity, expected_builds=expected, metadata=wide.metadata,
    ):
        yield


if __name__ == "__main__":
    with experiment():
        rt.main()
