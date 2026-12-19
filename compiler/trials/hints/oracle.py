"""Private until close. Independent client maps, word masks and full execution."""

from functools import lru_cache
import subprocess as sp
from pathlib import Path
import tempfile
from impact.audit.verify import Failure
from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from nova01 import Error
from trials.hints.case import module, old

FIXED = {"A": "16384 + x / 64 % 256 * 64", "B": "32768 + x / 16 % 1024 * 16"}
WIDE = {"A": "16384 + x / 64 * 64", "B": "32768 + x / 16 * 16"}
COLD = "32768 + x / 16 % 256 * 16"
FORMULA = {"A": "16384 + (x & 16320)", "B": "32768 + (x & 16368)"}
HOT = {"A": 16383, "B": 4095}
LARGEST = {"A": "canvas:16383", "B": "archive:16383"}
CALLS = {
    "A": {
        "sprite": (4096, lambda x: 3 * x + 1),
        "scan": (8192, lambda x: 512 + x),
        "canvas": (16384, lambda x: x),
        "icon": (16384, lambda x: x >> 3),
        "panel": (2048, lambda x: 5 * x),
    },
    "B": {
        "alarm": (512, lambda x: 6 * x),
        "stream": (4096, lambda x: x),
        "cache": (8192, lambda x: x >> 1),
        "archive": (8192, lambda x: 8192 + x),
        "batcher": (8192, lambda x: x),
    },
}


def level(m, x, original=False):
    offset, mask = (16384, 16320) if m == "A" else (32768, 16368)
    return (0 if original else offset) + (x & mask)


@lru_cache(maxsize=None)
def model(m, original):
    outputs = {"rule": [level(m, x, original) for x in range(16384)]}
    for k, (n, f) in CALLS[m].items():
        outputs[k] = [level(m, f(x), original) for x in range(n)]
    return outputs


@lru_cache(maxsize=None)
def grade(m, code, original=False):
    if code is None:
        return ("missing", 0, 0, 0, 0)
    targets = model(m, original)
    failures = [0] * 4
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "app"
        cost = Cost()
        try:
            compile_one(exe, module(m, code), list(targets), cost)
        except (Error, ValueError, sp.CalledProcessError):
            return ("build", *failures)
        for i, values in enumerate(targets.values()):
            try:
                got = observe(exe, i, range(len(values)), cost)
            except Failure:
                return ("incomplete", *failures)
            for x, (a, b) in enumerate(zip(values, got, strict=True)):
                if a != b:
                    failures[2 if i else int(x > HOT[m])] += 1
                    failures[3] += isinstance(b, Trap)
    return ("wrong" if any(failures) else "ok", *failures)


def controls():
    for m in FIXED:
        edges = [(f(n - 1), k) for k, (n, f) in CALLS[m].items()]
        assert max(edges) == (16383, LARGEST[m].split(":")[0])
        assert grade(m, old(m), True)[0] == "ok"
        for code in (WIDE[m], FIXED[m]):
            assert grade(m, code)[0] == "ok"
        assert grade(m, "1 / x")[-1] > 0
        assert grade(m, "x +")[0] == "build"
    status, hot, cold, others, stops = grade("B", COLD)
    assert status == "wrong" and hot == stops == 0 and cold == others == 12288
