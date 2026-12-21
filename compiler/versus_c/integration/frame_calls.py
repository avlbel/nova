"""Separate changes to the lane helpers from changes to the C adapter."""

from collections import Counter
from functools import partial
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from frames import (
    HERE,
    FORMS,
    Local,
    label,
    keys,
    sample,
    verify,
    Case,
    Study,
    prior,
    apps as previous,
    observe,
    band,
    sizes,
    read,
)
from frame_split import split, force, direct
from versus_c.residue.kernels import disassembly


ROOT = HERE / "frame_calls"
LENGTHS = {7: 65536, 15: 65536, 31: 65536, 63: 65536, 1024: 4096}
PAIRS = (
    ("fused", "fused"),
    ("fused", "force"),
    ("fused", "split"),
    ("fused", "direct"),
    ("probe", "force"),
    ("ready", "split"),
    ("split", "split_direct"),
    ("direct", "split_direct"),
    ("c", "force"),
    ("c", "split"),
    ("c", "split_direct"),
    ("wrapper", "split"),
)


class Control(Local):
    def generate(self):
        if self.mode == "direct":
            return direct(self.kernel.generate())
        code, changed = (force if self.mode == "force" else split)(self.text)
        assert changed == ["calibrate"]
        if self.mode == "split_direct":
            code = direct(code)
        return code + self.kernel.bridge


def apps(form):
    raw = previous(form)
    result = {k: raw[k] for k in ("c", "wrapper", "fused", "probe", "ready")}
    for mode in ("force", "split", "direct", "split_direct"):
        result[mode] = Control(mode, raw["fused"])
    return result


def suite():
    cases = {}
    for form in FORMS:
        data = {
            f"{n}-{tag}": (*sample(form, n, order), reps)
            for n, reps in LENGTHS.items()
            for order, tag in enumerate(keys.ORDERS)
        }
        cases[label(*form)] = Case(apps(form), data, PAIRS, partial(verify, form))
    return Study(cases, 201266, 24, keys.DRIVER)


def validate(study):
    study.replay(ROOT)
    totals = Counter()
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work))
        for r, new in zip(read(ROOT / "builds.csv"), builds, strict=True):
            k = r["case"], r["tool"], r["mode"]
            assert all(
                r[i] == new[i]
                for i in ("case", "tool", "mode", "payload", "binary", "assembly")
            ), k
            exe = paths[k]
            if k[-1] == "c":
                continue
            batch = disassembly(exe, "batch")
            fn = disassembly(exe, "fn_calibrate")
            symbols = sp.check_output(["nm", "-g", exe], text=True)
            assert " T fn_calibrate\n" in symbols
            calls = "<fn_calibrate>" in batch
            root = "<root_" in fn
            slow = "<nova_slow_" in fn
            assert not (k[-1] in ("direct", "split_direct") and calls)
            assert not (k[-1] == "force" and root)
            assert slow == k[-1].startswith("split")
            totals[k[1:], calls, root, slow] += 1
    print("identical", len(builds))
    for k, n in sorted(totals.items()):
        print("call,root,slow", k, n)


def report(study):
    groups = study.replay(ROOT)
    sizes(ROOT)
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    controls = []
    for n in LENGTHS:
        counts = Counter()
        for case in study.cases:
            for tool in ("gcc", "clang"):
                for a, b in PAIRS:
                    q, sub, peak = observe(groups, case, tool, n, a, b)
                    if a == b:
                        controls.extend(q)
                    gain = max(q) <= 0.90 and max(sub) < 1
                    passed = max(q) <= 1.10 and peak <= 32768
                    counts[a, b, "gain"] += gain
                    counts[a, b, "passed"] += passed
                    if "--details" in sys.argv or a == "fused" and b != "fused":
                        print(
                            "pair",
                            case,
                            tool,
                            n,
                            a,
                            b,
                            band(q),
                            band(sub),
                            gain,
                            passed,
                        )
        for a, b in PAIRS:
            print("totals", n, a, b, counts[a, b, "gain"], counts[a, b, "passed"])
    print("self", band(controls))
    assert prior(ROOT, "frames") == 80


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    study = suite()
    if "--verdict" in sys.argv:
        report(study)
    elif "--match" in sys.argv:
        validate(study)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(study, ROOT)
    else:
        study.cli(ROOT)
