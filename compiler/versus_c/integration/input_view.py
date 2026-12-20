"""Separate reads of the descriptor from the choice of loop schedule."""

from dataclasses import dataclass, replace
from functools import cache, partial
import os
import sys

import keys
from reduce_factors import Count, match, verdict, HERE, Case, Study, Kernel, lower
from mixed import invoke, MAX, PEERS


NO_UNROLL = """
#if defined(__clang__)
#pragma clang loop unroll(disable)
#endif
"""


def inhibit(code, loop):
    assert loop in code
    return code.replace(loop, NO_UNROLL + loop, 1)


def diagnostic(code, variant):
    # Only for the two fixed source files in this measurement. The general
    # snapshot experiment in reduction.py uses the typed parameter instead.
    before, end = code.split('resize_frame(v_keys.frame,v_events->len,"6:9");')
    fast, slow = end.split("} else {", 1)
    if variant == "no_unroll":
        fast = inhibit(fast, "for(;;){")
    if variant in ("len", "locals"):
        assert fast.count("(*v_events).len") == 1
        fast = "\nsize_t fixed_len=v_events->len;" + fast.replace(
            "(*v_events).len", "fixed_len"
        )
    if variant in ("ptr", "locals"):
        assert fast.count("(*v_events).data") == 1
        fast = "\nsize_t *fixed_data=v_events->len?v_events->data:NULL;" + fast.replace(
            "(*v_events).data", "fixed_data"
        )
    return (
        before
        + 'resize_frame(v_keys.frame,v_events->len,"6:9");'
        + fast
        + "} else {"
        + slow
    )


@dataclass(frozen=True)
class Local:
    text: str
    mode: str
    divisor: int

    def generate(self):
        fused = self.mode == "fused"
        view = self.mode in ("view", "no_unroll", "view_wide")
        code, sites, pre = lower(
            self.text,
            stream=fused,
            reserve=not fused,
            snapshot=view,
            pack=self.mode != "view_wide",
        )
        assert sites == [("summary", "16:16", self.divisor - 1)] and pre == (
            [] if fused else ["summary"]
        )
        assert ("nova_input=" in code) == view
        if self.mode in ("len", "ptr", "locals", "no_unroll"):
            code = diagnostic(code, self.mode)
        return code + keys.BRIDGE


def programs(divisor):
    ref = keys.kernels(True)
    apps = {}
    for mode in ("base", "c", "two", *PEERS):
        source = ref[mode].text
        assert source.count("251") >= 1
        source = source.replace("251", str(divisor))
        if divisor == 4096:
            source = source.replace("uint8_t", "uint16_t")
        apps[mode] = replace(ref[mode], text=source)
    source = apps["base"].text
    for mode in ("both_count", "stream_count"):
        apps[mode] = Count(source, mode)
    for mode in (
        "joint",
        "fused",
        "view",
        "len",
        "ptr",
        "locals",
        "no_unroll",
        "view_wide",
    ):
        apps[mode] = Local(source, mode, divisor)
    apps["c_unroll_off"] = Kernel(
        inhibit(apps["two"].text, "for(size_t i=0;i<n;i++) keys"), "c_unroll_off"
    )
    return apps


@cache
def sample(divisor, n, order, seed=61):
    args, expected = keys.batch(n, order, 1, seed)
    if divisor == 251:
        return args, expected
    # The driver's permutations are identical in both cases. Sum, maximum
    # and population do not depend on order. Its checksum does.
    state = seed
    high = count = total = 0
    for i in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        x = [MAX, 0, 1, MAX - 1][i] if order == 3 and i < 4 else state
        k = x % divisor
        high = max(high, k)
        count += int(k >= 100)
        total += k
    return args, [high + count + total, MAX, MAX, MAX]


def check(divisor, exe, k):
    for n in (0, 1, 2, 7, 8, 9, 31, 32, 33, 63, 64, 65, 257, 1023, 32768, 1000000):
        for order in range(4):
            args, expected = sample(divisor, n, order, 4294967295)
            assert invoke(exe, args, 2)[0] == expected, (k.mode, n, order)


PAIRS = (
    ("two", "two"),
    ("view", "view"),
    ("joint", "view"),
    ("joint", "ptr"),
    ("joint", "len"),
    ("joint", "locals"),
    ("len", "locals"),
    ("ptr", "locals"),
    ("locals", "view"),
    ("view", "no_unroll"),
    ("two", "c_unroll_off"),
    ("c_unroll_off", "no_unroll"),
    ("view_wide", "view"),
    ("view", "fused"),
    ("stream_count", "fused"),
    ("both_count", "view"),
    ("stream_count", "view"),
    ("base", "view"),
    ("two", "view"),
    ("two", "fused"),
    ("c", "view"),
    ("c", "fused"),
    ("c", "two"),
    ("c", "c"),
) + tuple(("c", k) for k in PEERS)


def suite():
    cases = {}
    for divisor in (251, 4096):
        data = {
            f"{n}-{tag}": (*sample(divisor, n, o), reps)
            for n, reps in keys.SIZES.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[str(divisor)] = Case(
            programs(divisor), data, PAIRS, partial(check, divisor)
        )
    return Study(cases, 201256, 32, keys.DRIVER)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    folder = HERE / "input_view"
    if "--verdict" in sys.argv:
        verdict(suite(), folder, ("view",))
    elif "--match" in sys.argv:
        match(suite(), folder)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(suite(), folder)
    else:
        suite().cli(folder)
