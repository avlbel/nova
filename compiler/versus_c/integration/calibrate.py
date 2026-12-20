"""CLI-only transfer. Two historical formulas and two equal-width sensors."""

from dataclasses import dataclass
from functools import partial, cache
import os
import sys

import input_view as prior
from ir_check import generate
from mixed import HERE, PEERS, MAX, invoke
from reduce_factors import Case, Study, Kernel, verdict, match, read, keys
from test_irreduce01 import SENSOR

PAIRS = (
    ("c", "c"),
    ("two", "two"),
    ("view", "view"),
    ("fused", "fused"),
    ("view", "fused"),
    ("joint", "view"),
    ("both_count", "view"),
    ("stream_count", "view"),
    ("stream_count", "fused"),
    ("base", "view"),
    ("base", "fused"),
    ("c", "view"),
    ("c", "fused"),
    ("two", "view"),
    ("two", "fused"),
    ("c", "two"),
) + tuple(("c", k) for k in PEERS)


@dataclass(frozen=True)
class Nova:
    text: str
    mode: str
    bridge: str

    def generate(self):
        return generate(self.text, self.mode) + self.bridge


def apps(divisor):
    if divisor in (251, 4096):
        old = prior.programs(divisor)
        programs = {k: old[k] for k in ("c", "two", *PEERS)}
        text = old["base"].text
        bridge = keys.BRIDGE
    else:

        def formula(ext):
            src = (HERE / ("calibrate." + ext)).read_text()
            assert "1009" in src
            return src.replace("1009", str(divisor))

        programs = {}
        for k, ext in (
            ("c", "c"),
            ("two", "c"),
            ("cpp", "c"),
            ("go", "go"),
            ("rust", "rs"),
            ("goose", "goose"),
        ):
            prefix = "#define TWO_PASSES\n" if k == "two" else ""
            programs[k] = Kernel(prefix + formula(ext), k)
        text = SENSOR.replace("1009", str(divisor))
        bridge = keys.BRIDGE.replace("fn_summary", "fn_calibrate")
    for mode in ("base", "both_count", "stream_count", "joint", "view", "fused"):
        programs[mode] = Nova(text, mode, bridge)
    return programs


@cache
def sample(divisor, n, order, seed=61):
    if divisor in (251, 4096):
        return prior.sample(divisor, n, order, seed)
    args, _ = keys.batch(n, order, 1, seed)
    # A single scalar oracle for the two outputs folded together. The
    # driver's first three permutations preserve this unordered result.
    state = seed
    score = 0
    for i in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        value = [MAX, 0, 1, MAX - 1][i] if order == 3 and i < 4 else state
        z = 3 * (value % divisor) + 7
        score += z + (z > 1700)
    return args, [score, MAX, MAX, MAX]


def verify(divisor, exe, k):
    for n in (
        0,
        1,
        2,
        7,
        8,
        9,
        15,
        16,
        17,
        31,
        32,
        33,
        63,
        64,
        65,
        257,
        1023,
        32768,
        1000000,
    ):
        for order in range(4):
            args, expected = sample(divisor, n, order, 4294967295)
            assert invoke(exe, args, 2)[0] == expected, (k.mode, n, order)


def suite():
    cases = {}
    for d in (251, 4096, 1009, 1024):
        data = {
            f"{n}-{tag}": (*sample(d, n, o), reps)
            for n, reps in keys.SIZES.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[str(d)] = Case(apps(d), data, PAIRS, partial(verify, d))
    return Study(cases, 201259, 32, keys.DRIVER)


def compare(root):
    previous = HERE / "input_view"
    new = read(root / "inputs.csv")
    assert all(r in new for r in read(previous / "inputs.csv"))
    old = {(r["case"], r["tool"], r["mode"]): r for r in read(previous / "builds.csv")}
    same = 0
    for row in read(root / "builds.csv"):
        key = row["case"], row["tool"], row["mode"]
        if key in old:
            assert all(
                row[field] == old[key][field]
                for field in ("payload", "binary", "assembly")
            ), key
            same += 1
    print("matched #112", same)
    assert same == 48


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    folder = HERE / "calibrate"
    if "--verdict" in sys.argv:
        verdict(suite(), folder, ("view", "fused"), ("base", "c", "two"))
        compare(folder)
    elif "--match" in sys.argv:
        match(suite(), folder)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(suite(), folder)
    else:
        suite().cli(folder)
