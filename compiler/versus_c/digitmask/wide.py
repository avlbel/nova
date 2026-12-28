"""One type edit in the C reference. Use the existing driver and schedule."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import timing
from timing import candidate, rt
from cases import digest, stamp

MODES = ("c", "wide", "mask")
PAIRS = (("c", "c"), ("wide", "c"), ("mask", "wide"), ("wide", "wide"))
BRIDGE = rt.native.bridge
META = rt.metadata
ROOT = candidate.ROOT / "width"


def sources():
    apps = {}
    for task, source in candidate.compare.sources().items():
        text = rt.native.foreign.source(task, "c")
        old = "int32_t count = 0;"
        assert text.count(old) == 1
        apps[task, "c"] = text
        apps[task, "wide"] = text.replace(old, "size_t count = 0;")
        apps[task, "mask"] = source
    return apps


def generate(source, mode):
    if mode in ("c", "wide"):
        return source, None
    code, trace = timing.generate(source, mode)
    task, = [t for t, s in candidate.compare.sources().items() if source == s]
    # Pass complete translation units to the builder for all three variants.
    return code + BRIDGE(task), trace


def identity(task, mode, source, code, trace):
    if mode in ("c", "wide"):
        assert trace is None and source == code
    else:
        assert mode=="mask" and trace["applied"] and trace["variant"]=="window"
    return dict(task=task, mode=mode, decision="window" if trace else "",
                trace=stamp(trace) if trace else "", source=digest(source),
                unit=digest(code), emitted=digest(code), c_bytes=len(code.encode()))


def expected(apps):
    return {key:identity(*key,source,*generate(source,key[1])) for key,source in apps.items()}


def metadata(seed):
    return dict(META(seed), bridge={t:digest(BRIDGE(t)) for t in rt.TASKS})


@contextmanager
def experiment():
    with patch.object(rt.native, "bridge", lambda task: ""), patch.multiple(
        rt, compare=SimpleNamespace(ROOT=ROOT), MODES=MODES, PAIRS=PAIRS, SEEDS=timing.SEEDS, sources=sources,
        generate=generate, identity=identity, expected_builds=expected, metadata=metadata,
    ):
        yield


if __name__=="__main__":
    with experiment():
        rt.main()
