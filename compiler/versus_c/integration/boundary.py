"""Diagnostic changes at the external C adapter only, preserving Nova checks."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import re
from statistics import median
import subprocess as sp
import sys
import tempfile

from shapes import (
    HERE,
    FORMS,
    programs,
    label,
    sample,
    verify,
    keys,
    Study,
    Case,
    read,
)
from versus_c.residue.kernels import disassembly
from versus_c.pipeline.report import ratios, band, sizes

ROOT = HERE / "boundary"
LENGTHS = {31: 65536, 32: 65536, 33: 65536, 1024: 4096}
PAIRS = (
    ("c", "c"),
    ("fused", "fused"),
    ("c", "fused"),
    ("c", "wrapper"),
    ("fused", "inline"),
    ("c", "inline"),
    ("wrapper", "fused"),
)


def wrapper(source):
    start = "void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {"
    assert source.count(start) == 1 and source.count("dst[0]=") == 1
    # Keep the helper externally visible to avoid cross-call specialization of
    # its arguments. The original C function is compiled in C mode.
    header = source[: source.index("#ifdef __cplusplus")]
    body = source.split(start)[1].replace("dst[0]=", "return ")
    return (
        header
        + """
typedef struct { void *data; size_t top, depth, capacity; } NStack;
typedef struct { NStack *stack; size_t mark, level; } NFrame;
typedef struct { NFrame frame; size_t len; size_t *data; } Descriptor;

__attribute__((noinline)) size_t fn_calibrate(Descriptor *input) {
    size_t *xs=input->data;
    size_t n=input->len;"""
        + body
        + """
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    Descriptor events={.data=xs,.len=n};
    dst[0]=fn_calibrate(&events);
}
"""
    )


@dataclass(frozen=True)
class Adapter:
    mode: str
    kernel: object

    @property
    def text(self):
        return self.kernel.text

    def generate(self):
        code = self.kernel.generate()
        if self.mode == "wrapper":
            return wrapper(code)
        assert self.mode == "inline"
        name = "size_t fn_calibrate("
        assert code.count(name) == 1
        return code.replace(
            name, "static inline __attribute__((always_inline)) " + name
        )


def suite():
    cases = {}
    for form in FORMS:
        all_apps = programs(form)
        apps = {name: all_apps[name] for name in ("c", "fused")}
        apps["wrapper"] = Adapter("wrapper", apps["c"])
        apps["inline"] = Adapter("inline", apps["fused"])
        samples = {
            f"{n}-{tag}": (*sample(form, n, o), reps)
            for n, reps in LENGTHS.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[label(*form)] = Case(apps, samples, PAIRS, partial(verify, form))
    return Study(cases, 201263, 32, keys.DRIVER)


def fields(text):
    parts = re.compile(r"typedef\s+struct\s*\{([^{}]+)\}\s*(\w+);")
    return [
        ("".join(body.split()), name.replace("Array_0_usize", "Descriptor"))
        for body, name in parts.findall(text)
        if name in ("Descriptor", "Array_0_usize", "NFrame", "NStack")
    ]


def validate(study):
    study.replay(ROOT)
    for case in study.cases.values():
        reference = case.kernels["fused"].generate()
        candidate = case.kernels["inline"].generate()
        assert (
            candidate.replace("static inline __attribute__((always_inline)) ", "")
            == reference
        )
        assert len(fields(reference)) == 3
        assert fields(case.kernels["wrapper"].generate()) == fields(reference)
    old = {
        (r["case"], r["tool"], r["mode"]): r
        for r in read(HERE / "shapes" / "builds.csv")
    }
    same = calls = 0
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work))
        for r, new in zip(read(ROOT / "builds.csv"), builds, strict=True):
            key = r["case"], r["tool"], r["mode"]
            for prior in (r, old.get(key)):
                if prior:
                    assert all(
                        new[k] == prior[k]
                        for k in (
                            "case",
                            "tool",
                            "mode",
                            "payload",
                            "binary",
                            "assembly",
                        )
                    ), key
            same += key in old
            body = disassembly(paths[key], "batch")
            found = re.findall(r"(?:jmp|call)\s+\w+ <fn_calibrate[^>]*>", body)
            assert len(found) == int(key[-1] in ("wrapper", "fused")), (key, found)
            calls += len(found)
            if key[-1] == "inline":
                symbols = sp.check_output(["nm", paths[key]], text=True)
                assert "fn_calibrate" not in symbols
    print("identical", len(builds), "prior", same, "calls", calls)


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
        passes = [0] * 4
        for case in study.cases:
            for tool in ("gcc", "clang"):
                stats = {}
                us = {}
                for a, b in PAIRS:
                    rows = [
                        groups[case, tool, f"{n}-{order}", a, b]
                        for order in keys.ORDERS
                    ]
                    q = [ratios(g) for g in rows]
                    main, sub = [v[0] for v in q], [x for v in q for x in v[1:]]
                    peak = max(r[4] for g in rows for r in g)
                    stats[a, b] = main, sub, peak
                    if a == b:
                        controls.extend(main)
                    if a == "c":
                        us[b] = round(median(r[1] for r in rows[0]) / LENGTHS[n], 2)
                    if "--details" in sys.argv:
                        print("pair", case, tool, n, a, b, band(main), band(sub), peak)

                def within(a, b):
                    q, _, peak = stats[a, b]
                    return max(q) <= 1.10 and peak <= 32768

                change, sub, _ = stats["fused", "inline"]
                success = max(change) <= 0.90 and max(sub) < 1 and within("c", "inline")
                tests = (
                    within("c", "fused"),
                    within("c", "inline"),
                    within("wrapper", "fused"),
                    success,
                )
                passes = [x + y for x, y in zip(passes, tests)]
                print("trial", case, tool, n, *tests, band(change), us)
        print("passed", n, *passes)
    print("self", band(controls))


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
