"""Use decimal's direct-pair protocol in a private, single-threaded process."""
from unittest.mock import patch

import candidate
import ir01
import runtime as rt
from cases import digest, stamp

SEEDS = (201781, 201782)
MODES = ("c", "window", "mask")
PAIRS = (("window", "window"), ("mask", "window"), ("mask", "c"), ("c", "c"))


def sources():
    apps = {}
    for task, source in candidate.compare.sources().items():
        apps[task, "c"] = rt.native.foreign.source(task, "c")
        apps[task, "window"] = apps[task, "mask"] = source
    return apps


def generate(source, mode):
    if mode == "c":
        return source, None
    with candidate.compiler(mode):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        code = comp.build(library=True)
        return code, comp.trace["work"]["digits"]


def identity(task, mode, source, code, trace):
    if mode == "c":
        assert trace is None and source == code
        unit = code
    else:
        assert trace["applied"] and trace["variant"] == "window"
        unit = code + rt.native.bridge(task)
    return dict(task=task, mode=mode, decision=trace["variant"] if trace else "",
                trace=stamp(trace) if trace else "", source=digest(source),
                emitted=digest(code), c_bytes=len(code.encode()), unit=digest(unit))


def expected_builds(apps):
    rows = {key: identity(*key, src, *generate(src, key[1])) for key, src in apps.items()}
    for task in rt.TASKS:
        old, new = rows[task, "window"], rows[task, "mask"]
        assert old["source"] == new["source"] and old["trace"] == new["trace"]
        assert old["emitted"] != new["emitted"]
    return rows


def experiment():
    # rt.main reads compare.ROOT for the two default archive directories.
    return patch.multiple(rt, compare=candidate, MODES=MODES, PAIRS=PAIRS, SEEDS=SEEDS,
                          sources=sources, generate=generate, identity=identity,
                          expected_builds=expected_builds)


if __name__ == "__main__":
    with experiment():
        rt.main()
