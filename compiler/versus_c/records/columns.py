"""Separate output slices at the existing, trusted batch wrapper."""

from functools import partial
from pathlib import Path
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.native import FLAGS
from versus_c.records.bench import (
    Case,
    Study,
    HERE,
    SIZES,
    Kernel,
    COMPILERS,
    bridge,
    kernels,
    samples,
    verify,
    width,
)
from versus_c.records.controls import wide, verdict, inspect, measure, band
from versus_c.records.fieldpass import Carry

TARGETS = ("telemetry", "page")
REFS = ("c", "wide", "csplit", "wsplit", "base", "once")


def split(text, case, separate):
    assert case in TARGETS
    k = width(case) - 2
    head, sep, body = text.partition("void batch(")
    assert sep
    entry, delim, loop = body.partition(f"size_t n=len/{k + 2};")
    assert delim and "restrict out" in entry
    qual = "restrict " if separate else ""
    params = ", ".join(f"size_t *{qual}{p}" for p in ("a", "records", "l", "r"))
    for j, p in enumerate(("l", "r"), k):
        loop = loop.replace(f"out+{j}*n", p).replace(f"out[{j}*n+i]", f"{p}[i]")
    loop = loop.replace("(S_Record *)out", "(S_Record *)records").replace(
        "out[", "records["
    )
    assert "out" not in loop
    return (
        head
        + f"static inline __attribute__((always_inline)) void columns(size_t n, {params}) {{"
        + loop
        + sep
        + entry
        + delim
        + f"""
    columns(n,a,out,out+{k}*n,out+{k + 1}*n);
}}
"""
    )


class Disjoint(Kernel):
    def generate(self):
        return self.cls(self.text).build(True) + split(
            bridge(self.case), self.case, self.mode == "columns"
        )


def suite():
    cases = {}
    for changed in (False, True):
        for task in TARGETS:
            apps = kernels(task, changed, {**COMPILERS, "carry": Carry}, ())
            apps["wide"] = wide(task, changed)
            for k, reference in (("csplit", "c"), ("wsplit", "wide")):
                apps[k] = Kernel(split(apps[reference].text, task, True), k, task)
            for k in ("plain", "columns"):
                apps[k] = Disjoint(apps["carry"].text, k, task, Carry)
            pairs = (("c", "c"), ("c", "csplit")) + tuple(
                (k, "columns") for k in (*REFS, "plain", "carry")
            )
            key = task + "_edit" if changed else task
            cases[key] = Case(
                apps,
                samples(task, changed, 201228 + changed),
                pairs,
                partial(verify, task, changed),
            )
    return Study(cases, 201228, 32)


def compare(study, root):
    verdict(study, root, ("columns",), verbose="--details" in sys.argv, previous="once")
    groups = study.replay(root)
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:

                def check(a):
                    return measure(groups, case, tool, n, a, "columns")

                gain, sub, _ = check("plain")
                ok = all(
                    max(q) <= 1.1 and mem <= 32768 for q, _, mem in map(check, REFS)
                )
                print(
                    "full",
                    case,
                    tool,
                    n,
                    ok,
                    "vs split C",
                    *(band(check(k)[0]) for k in REFS[2:4]),
                    "carry",
                    band(check("carry")[0]),
                    "plain",
                    band(gain),
                    band(sub),
                    "gain",
                    max(gain) <= 0.8 and max(sub) < 1,
                )


def remarks(study):
    for (name, tool, mode), app in study.programs():
        if tool != "clang":
            continue
        result = sp.run(
            [
                "clang",
                *FLAGS,
                "-std=c11",
                "-Rpass=loop-vectorize",
                "-Rpass-analysis=loop-vectorize",
                "-Rpass-missed=loop-vectorize",
                "-x",
                "c",
                "-c",
                "-",
                "-o",
                "/dev/null",
            ],
            input=app.generate(),
            text=True,
            check=True,
            capture_output=True,
        )
        for line in result.stderr.splitlines():
            if "remark:" in line:
                print(name, mode, line)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "columns"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--remarks" in sys.argv:
        remarks(suite())
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None)
    else:
        suite().cli(root)
