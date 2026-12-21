"""Delayed frame entry in selected, checked stream pairs."""

from collections import Counter
from dataclasses import dataclass
from functools import partial
import os
from statistics import median
import sys

from boundary import Adapter, LENGTHS as ORIGINAL, ratios, band, sizes
from shapes import (
    HERE,
    label,
    keys,
    FORMS,
    programs,
    sample,
    verify,
    Case,
    Study,
    read,
    match,
    PEERS,
)
from frame_probe import lower

ROOT = HERE / "frames"
LENGTHS = {7: 65536, **ORIGINAL}
MODES = ("probe", "ready")
PAIRS = (
    (
        ("c", "c"),
        ("fused", "fused"),
        ("c", "fused"),
        ("c", "wrapper"),
        ("probe", "ready"),
    )
    + tuple((a, b) for a in ("fused", "c", "wrapper", "base") for b in MODES)
    + tuple(("c", k) for k in PEERS)
)


@dataclass(frozen=True)
class Local:
    mode: str
    kernel: object

    @property
    def text(self):
        return self.kernel.text

    def generate(self):
        code, changed = lower(self.text, self.mode)
        assert changed == ["calibrate"]
        return code + self.kernel.bridge


def apps(form):
    raw = programs(form)
    result = {k: raw[k] for k in ("c", "base", "fused", *PEERS)}
    result["wrapper"] = Adapter("wrapper", raw["c"])
    for k in MODES:
        result[k] = Local(k, raw["fused"])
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
    return Study(cases, 201265, 24, keys.DRIVER)


def prior(root, folder):
    old = {
        (r["case"], r["tool"], r["mode"]): r for r in read(HERE / folder / "builds.csv")
    }
    same = 0
    for new in read(root / "builds.csv"):
        key = new["case"], new["tool"], new["mode"]
        if key in old:
            assert all(
                old[key][k] == new[k]
                for k in ("source", "payload", "binary", "assembly")
            ), key
            same += 1
    print("identical to", folder, same)
    return same


def observe(groups, case, tool, n, a, b, *, orders=keys.ORDERS):
    rows = [groups[case, tool, f"{n}-{tag}", a, b] for tag in orders]
    q = [ratios(g) for g in rows]
    main, sub = [v[0] for v in q], [x for v in q for x in v[1:]]
    peak = max(r[4] for g in rows for r in g)
    return main, sub, peak


def report(study, root, lengths=LENGTHS, modes=MODES):
    groups = study.replay(root)
    sizes(root)
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    controls = []
    for n, reps in lengths.items():
        counts = Counter()
        for case, config in study.cases.items():
            for tool in ("gcc", "clang"):
                stats = {}
                times = {}
                for a, b in config.pairs:
                    q, sub, peak = stats[a, b] = observe(groups, case, tool, n, a, b)
                    if a == b:
                        controls.extend(q)
                        if min(q) < 0.90 or max(q) > 1.10:
                            print("noise", case, tool, n, a, band(q))
                    if a == "c":
                        g = groups[case, tool, f"{n}-original", a, b]
                        times[b] = round(median(r[1] for r in g) / reps, 2)
                    if "--details" in sys.argv:
                        print("pair", case, tool, n, a, b, band(q), band(sub), peak)

                def within(a, b):
                    q, _, peak = stats[a, b]
                    return max(q) <= 1.10 and peak <= 32768

                for mode in modes:
                    q, sub, _ = stats["fused", mode]
                    gain = max(q) <= 0.90 and max(sub) < 1
                    passed = within("c", mode) and within("base", mode)
                    reg = max(q) > 1.10
                    counts[mode, "gain"] += gain
                    counts[mode, "passed"] += passed
                    counts[mode, "regression"] += reg
                    counts[mode, "wrapper"] += within("wrapper", mode)
                    print(
                        "trial",
                        case,
                        tool,
                        n,
                        mode,
                        gain,
                        passed,
                        reg,
                        band(q),
                        band(stats["c", mode][0]),
                        band(stats["wrapper", mode][0]),
                    )
                print("ns", case, tool, n, times)
        for mode in modes:
            print(
                "totals",
                n,
                mode,
                *(counts[mode, k] for k in ("gain", "passed", "regression", "wrapper")),
            )
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    study = suite()
    if "--verdict" in sys.argv:
        report(study, ROOT)
        assert prior(ROOT, "shapes") == 112
        assert prior(ROOT, "boundary") == 48
    elif "--match" in sys.argv:
        match(study, ROOT)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(study, ROOT)
    else:
        study.cli(ROOT)
