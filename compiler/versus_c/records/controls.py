"""Separate use-site width, forced entry visibility and loop fusion."""

from functools import partial
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.calls.measure import read
from versus_c.pipeline.entry import Force
from versus_c.pipeline.report import band
from versus_c.records.bench import (
    Case,
    Study,
    HERE,
    CALLS,
    SIZES,
    Once,
    COMPILERS,
    Kernel,
    kernels,
    manual,
    verify,
    samples,
)
from versus_c.records.report import measure, table
from versus_c.residue.kernels import build, disassembly


class Word(Once):
    width = "size_t"


MODES = {**COMPILERS, "entry": Force, "word": Word}


def wide(case, changed=False):
    return Kernel(manual(case, changed).replace("uint32_t", "size_t"), "wide", case)


def suite():
    cases = {}
    for case in CALLS:
        apps = kernels(case, False, MODES, ())
        apps["wide"] = wide(case)
        pairs = (
            ("c", "c"),
            ("c", "wide"),
            ("c", "once"),
            ("wide", "once"),
            ("base", "entry"),
            ("base", "once"),
            ("entry", "once"),
        )
        if case in ("page", "raster"):
            pairs += (("once", "word"), ("base", "word"), ("wide", "word"), ("c", "word"))
        cases[case] = Case(apps, samples(case, False, 201223), pairs, partial(verify, case, False))
    return Study(cases, 201223, 40)


def verdict(study, root, modes, sizes=SIZES, verbose=False, previous=None):
    checked = table(study, root, modes, sizes, verbose=verbose)
    groups = study.replay(root)
    for case, config in study.cases.items():
        for tool in ("gcc", "clang"):
            for n in sizes:
                if ("c", "wide") in config.pairs:
                    narrow, splits, _ = measure(groups, case, tool, n, "c", "wide")
                    print("C width", case, tool, n, band(narrow), band(splits))
                for mode in modes:
                    other, _, peak = measure(groups, case, tool, n, "wide", mode)
                    keep = checked[case, tool, n, mode] and max(other) <= 1.1 and peak <= 32768
                    if previous:
                        ratios, _, extra = measure(groups, case, tool, n, previous, mode)
                        keep = keep and max(ratios) <= 1.10 and extra <= 32768
                        print("prior", case, tool, n, mode, band(ratios))
                    print("strict", case, tool, n, mode, band(other), keep)
                if ("once", "word") in config.pairs and ("c", "wide") in config.pairs:
                    values, parts, _ = measure(groups, case, tool, n, "once", "word")
                    both = max(narrow + values) <= 0.90 and max(splits + parts) < 1
                    print("Nova width", case, tool, n, band(values), band(parts), "both", both)


def inspect(study, root=None, skip=()):
    if root:
        study.replay(root)
        saved = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    for key, k in study.programs():
        name, tool, mode = key
        if mode in skip:
            continue
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "one"
            row = build(folder, tool, k)
            if root:
                assert all(
                    row[field] == saved[key][field] for field in ("payload", "binary", "assembly")
                ), key
            body = disassembly(folder / "app", "batch")
            calls = re.findall(r"(?:jmp|call)\s+\w+ <((?:fn_run|columns|internal_\w+)[^>]*)>", body)
            for target in set(calls):
                if target.startswith(("columns", "internal_")):
                    body += disassembly(folder / "app", target)
            ops = set(re.findall(r"\b(vp(?:add|mul|and|sub|sr|sl)\w+)", body))
            print(
                name,
                tool,
                mode,
                ",".join(calls) or "local",
                len(body.splitlines()),
                ",".join(sorted(ops)) or "-",
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "controls"
    if "--verdict" in sys.argv:
        verdict(suite(), root, ("once",), verbose="--details" in sys.argv)
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None)
    elif "--validate" in sys.argv:
        from versus_c.records.validate import cli

        sys.argv.remove("--validate")
        cli({"base": MODES["base"], "word": Word}, tasks=("raster", "page"))
    else:
        suite().cli(root)
