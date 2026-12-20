"""Preserve the disjoint array parameters across a non-inlined boundary."""

from functools import partial
from pathlib import Path
import re
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.columns import (
    Study,
    Case,
    HERE,
    SIZES,
    Kernel,
    Disjoint,
    FLAGS,
    REFS,
    verify,
    samples,
    band,
    measure,
    verdict,
    inspect,
    remarks,
    suite as inlined,
)


def outside(text):
    marker = "static inline __attribute__((always_inline)) void columns("
    assert text.count(marker) == 1
    return text.replace(marker, "static __attribute__((noinline)) void columns(")


class Outside(Disjoint):
    def generate(self):
        return outside(
            Disjoint(
                self.text,
                "columns" if self.mode == "separate" else "plain",
                self.case,
                self.cls,
            ).generate()
        )


BASELINES = (*REFS, "cout", "wout", "carry")


def suite():
    cases = {}
    for key, case in inlined().cases.items():
        apps = dict(case.kernels)
        kernel = apps.pop("plain")
        task = kernel.case
        changed = key.endswith("_edit")
        for mode, src in (("cout", "csplit"), ("wout", "wsplit")):
            apps[mode] = Kernel(outside(apps[src].text), mode, task)
        for mode in ("separate", "outside"):
            apps[mode] = Outside(kernel.text, mode, task, kernel.cls)
        pairs = (("c", "c"),) + tuple(
            (a, "separate") for a in (*BASELINES, "outside", "columns")
        )
        cases[key] = Case(
            apps,
            samples(task, changed, 201230 + changed),
            pairs,
            partial(verify, task, changed),
        )
    return Study(cases, 201230, 32)


def compare(study, root):
    verdict(
        study, root, ("separate",), verbose="--details" in sys.argv, previous="once"
    )
    groups = study.replay(root)
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:

                def check(a):
                    return measure(groups, case, tool, n, a, "separate")

                gain, sub, _ = check("columns")
                ok = all(
                    max(q) <= 1.1 and mem <= 32768
                    for q, _, mem in map(check, BASELINES)
                )
                print(
                    "full",
                    case,
                    tool,
                    n,
                    ok,
                    "vs split",
                    *(band(check(k)[0]) for k in ("csplit", "wsplit", "cout", "wout")),
                    "carry",
                    band(check("carry")[0]),
                    "outside",
                    band(check("outside")[0]),
                    "columns",
                    band(gain),
                    band(sub),
                    "gain",
                    max(gain) <= 0.8 and max(sub) < 1,
                )


def metadata(study):
    for (name, tool, mode), app in study.programs():
        if tool != "clang":
            continue
        result = sp.run(
            [
                "clang",
                *FLAGS,
                "-std=c11",
                "-emit-llvm",
                "-x",
                "c",
                "-S",
                "-",
                "-o",
                "-",
            ],
            input=app.generate(),
            text=True,
            capture_output=True,
            check=True,
        )
        for fun, body in re.findall(
            r"^define [^\n]*?@(batch|columns|internal_\w+)\b(.*?^})",
            result.stdout,
            re.M | re.S,
        ):
            stores = [s for s in body.splitlines() if s.strip().startswith("store ")]
            print(
                name,
                mode,
                fun,
                "noalias args",
                body.splitlines()[0].count("noalias"),
                "stores",
                len(stores),
                "alias scope",
                sum("!alias.scope" in s for s in stores),
                "vectors",
                sum("store <" in s for s in stores),
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "boundary"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--remarks" in sys.argv:
        remarks(suite())
    elif "--ir" in sys.argv:
        metadata(suite())
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None)
    else:
        suite().cli(root)
