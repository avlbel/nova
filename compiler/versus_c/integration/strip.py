"""Diagnostic Clang interleaving control on the already selected fast loop."""

from dataclasses import dataclass
from functools import partial
from statistics import median
import sys

from boundary import (
    HERE,
    LENGTHS,
    Case,
    Study,
    FORMS,
    programs,
    sample,
    label,
    keys,
    verify,
    read,
    ratios,
    band,
)
from shapes import match

ROOT = HERE / "strip"
PAIRS = (
    ("c", "c"),
    ("c", "c1"),
    ("fused", "header"),
    ("header", "one"),
    ("c", "one"),
    ("c1", "one"),
)
OLD = """for(;;){
size_t t2 = v_i;
size_t t3 = (*v_samples).len;
bool t4 = t2 < t3;
if(!t4)break;
size_t forwarded;"""
NEW = """for(; v_i < (*v_samples).len;){
size_t forwarded;"""
PRAGMA = """#ifdef __clang__
#pragma clang loop vectorize_width(8) interleave_count(1)
#endif
"""


@dataclass(frozen=True)
class Strip:
    mode: str
    kernel: object

    @property
    def text(self):
        return self.kernel.text

    def generate(self):
        code = self.kernel.generate()
        if self.mode == "c1":
            loop = "    for(size_t i=0;i<n;++i) {"
            assert code.count(loop) == 1
            return code.replace(loop, PRAGMA + loop)
        assert self.mode in ("header", "one") and code.count(OLD) == 1
        assert code.index(OLD) > code.index("if (v_samples->len <=")
        return code.replace(OLD, (PRAGMA if self.mode == "one" else "") + NEW)


def suite():
    cases = {}
    for form in FORMS:
        if form[0] != 1024:
            continue
        raw = programs(form)
        apps = {name: raw[name] for name in ("c", "fused")}
        for name in ("c1", "header", "one"):
            apps[name] = Strip(name, raw["c" if name == "c1" else "fused"])
        samples = {
            f"{n}-{tag}": (*sample(form, n, o), reps)
            for n, reps in LENGTHS.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[label(*form)] = Case(apps, samples, PAIRS, partial(verify, form))
    return Study(cases, 201264, 24, keys.DRIVER)


def report(study):
    groups = study.replay(ROOT)
    previous = {
        (r["case"], r["tool"], r["mode"]): r
        for r in read(HERE / "boundary" / "builds.csv")
    }
    same = 0
    for r in read(ROOT / "builds.csv"):
        key = r["case"], r["tool"], r["mode"]
        if key in previous:
            assert all(
                previous[key][x] == r[x] for x in ("payload", "assembly", "binary")
            )
            same += 1
    assert same == 16
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    controls = []
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n, reps in LENGTHS.items():
                for a, b in PAIRS:
                    rows = [
                        groups[case, tool, f"{n}-{tag}", a, b] for tag in keys.ORDERS
                    ]
                    q = [ratios(g) for g in rows]
                    main, sub = [v[0] for v in q], [x for v in q for x in v[1:]]
                    if a == b:
                        controls.extend(main)
                    status = (
                        "gain"
                        if max(main) <= 0.80 and max(sub) < 1
                        else "regression"
                        if max(main) > 1.10
                        else "-"
                    )
                    print(
                        "pair",
                        case,
                        tool,
                        n,
                        a,
                        b,
                        band(main),
                        band(sub),
                        status,
                        *(
                            round(median(r[i] for r in rows[0]) / reps, 2)
                            for i in (0, 1)
                        ),
                    )
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    study = suite()
    if "--verdict" in sys.argv:
        report(study)
    elif "--match" in sys.argv:
        match(study, ROOT)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(study, ROOT)
    else:
        study.cli(ROOT)
