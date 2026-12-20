"""Independent maximum, affine calibration and divisor under identical packing."""

from dataclasses import replace
from functools import cache, partial
import os
import sys

from calibrate import (
    apps,
    HERE,
    MAX,
    invoke,
    match,
    read,
    keys,
    Case,
    Study,
    PEERS,
    verdict,
)
from shape_source import change, FORMS

ROOT = HERE / "shapes"
MODES = ("base", "view", "fused")
PAIRS = (
    (
        ("c", "c"),
        ("two", "two"),
        ("view", "view"),
        ("fused", "fused"),
        ("view", "fused"),
        ("c", "two"),
    )
    + tuple((a, b) for a in ("c", "two", "base") for b in ("view", "fused"))
    + tuple(("c", k) for k in PEERS)
)


def label(d, affine, high):
    return str(d) + ("-cal" if affine else "-raw") + ("-max" if high else "")


def programs(form):
    return {
        k: replace(kernel, text=change(kernel.text, "nova" if k in MODES else k, *form))
        for k, kernel in apps(1009).items()
        if k in ("c", "two", *PEERS, *MODES)
    }


@cache
def oracle(n, boundary, seed):
    # Compute both scores from sufficient statistics of the residues.
    state = seed
    facts = {d: [0, 0, 0] for d in (1009, 1024)}
    for i in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        x = (MAX, 0, 1, MAX - 1)[i] if boundary and i < 4 else state
        for d, triple in facts.items():
            r = x % d
            triple[0] += r
            triple[1] += r >= 565
            if r > triple[2]:
                triple[2] = r
    return facts


def sample(form, n, order, seed=61):
    args, _ = keys.batch(n, order, 1, seed)
    d, affine, high = form
    total, count, peak = oracle(n, order == 3, seed)[d]
    if affine:
        total = 3 * total + 7 * n
        peak = 3 * peak + 7 if n else 0
    return args, [total + count + (peak if high else 0), MAX, MAX, MAX]


def verify(form, exe, k):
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
            args, expected = sample(form, n, order, 4294967295)
            assert invoke(exe, args, 2)[0] == expected, (form, k.mode, n, order)


def suite():
    cases = {}
    for form in FORMS:
        data = {
            f"{n}-{tag}": (*sample(form, n, o), reps)
            for n, reps in keys.SIZES.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[label(*form)] = Case(programs(form), data, PAIRS, partial(verify, form))
    return Study(cases, 201262, 24, keys.DRIVER)


def previous(root):
    folder = HERE / "calibrate"
    old = {(r["case"], r["tool"], r["mode"]): r for r in read(folder / "builds.csv")}
    same = 0
    for row in read(root / "builds.csv"):
        key = row["case"]
        if key in ("1009-cal", "1024-cal"):
            prior = old[key[:4], row["tool"], row["mode"]]
            assert all(
                row[field] == prior[field]
                for field in ("source", "payload", "binary", "assembly")
            )
            same += 1
    inputs = read(folder / "inputs.csv")
    original = [
        dict(r, case=r["case"][:4])
        for r in read(root / "inputs.csv")
        if r["case"] in ("1009-cal", "1024-cal")
    ]
    assert len(original) == 24 and all(row in inputs for row in original)
    assert same == 36
    print("matched #113", same)


def evaluate(study, root):
    from statistics import median
    from versus_c.pipeline.report import part, ratios, band

    groups = study.replay(root)
    passed = {}
    noisy = []
    for form in FORMS:
        case = label(*form)
        for tool in ("gcc", "clang"):
            for n in keys.SIZES:

                def entries(a, b):
                    return [
                        groups[case, tool, f"{n}-{tag}", a, b] for tag in keys.ORDERS
                    ]

                if any(
                    not 0.90 <= q <= 1.10
                    for mode in ("c", "two", "view", "fused")
                    for g in entries(mode, mode)
                    for q in ratios(g)[:1]
                ):
                    noisy.append((case, tool, n))
                ok = []
                for mode in ("view", "fused"):
                    if all(
                        ratios(g)[0] <= 1.10 and max(r[4] for r in g) <= 32768
                        for base in ("base", "c", "two")
                        for g in entries(base, mode)
                    ):
                        ok.append(mode)
                passed[form, tool, n] = ok
                if n != 1000000:
                    continue
                rows = entries("view", "fused")
                prefer_view = form[0] == 1009 and form[2]

                # Compute both directions directly rather than inverting a median.
                def relative(g):
                    return median(x / y if prefer_view else y / x for x, y, *_ in g)

                a, *sub = [relative(g) for g in part(rows[0])]
                primary = form[0] == 1024 or (prefer_view and tool == "clang")
                print(
                    "forecast",
                    case,
                    tool,
                    "view" if prefer_view else "fused",
                    ("pass" if a <= 0.9 and max(sub) < 1 else "miss")
                    if primary
                    else "control",
                    f"{100 * (a - 1):+.2f}",
                    band(sub),
                    band([relative(g) for g in rows]),
                )
    print("noisy", len(noisy), noisy)
    for mode in ("view", "fused"):
        print("constant", mode, sum(mode in ok for ok in passed.values()))
    print("either", sum(map(bool, passed.values())), len(passed))
    print("neither", [k for k, ok in passed.items() if not ok])
    for i, name in enumerate(("divisor", "affine", "max")):
        first = FORMS[0][i]
        for left, right in (("view", "fused"), ("fused", "view")):
            score = sum(
                (left if form[i] == first else right) in ok
                for (form, _, _), ok in passed.items()
            )
            print("rule", name, first, left, right, score)


def plans():
    import json
    from pathlib import Path
    import subprocess as sp
    import tempfile
    from ir_check import MODES as flags

    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova"
        for form in FORMS:
            path.write_text(programs(form)["base"].text)
            d, affine, high = form
            for mode in ("view", "fused"):
                out = sp.check_output(
                    [
                        sys.executable,
                        "-S",
                        HERE.parents[1] / "nova01.py",
                        "--library",
                        "--inspect",
                        *flags[mode],
                        path,
                    ],
                    text=True,
                )
                info = json.loads(out)["calibrate"]["ir"]
                assert info["storage_bits"] == 16 and len(info["count_sites"]) == 1
                (bound,) = info["sum_bounds"]
                assert bound["upper"] == (3 * d + 4 if affine else d - 1)
                if mode == "fused":
                    (pair,) = info["fusion"]["pairs"]
                    assert info["fusion"]["applied"] and pair["reads"] == (
                        4 if high else 2
                    )
                else:
                    assert (
                        info["reserve"]["snapshot"] == "samples"
                        and info["reserve"]["applied"]
                    )
                print(
                    label(*form),
                    mode,
                    info["storage_bits"],
                    bound["upper"],
                    info["count_sites"][0],
                )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    if "--plans" in sys.argv:
        plans()
        raise SystemExit
    study = suite()
    if "--verdict" in sys.argv:
        verdict(study, ROOT, ("view", "fused"), ("base", "c", "two"))
        evaluate(study, ROOT)
        previous(ROOT)
    elif "--match" in sys.argv:
        match(study, ROOT)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(study, ROOT)
    else:
        study.cli(ROOT)
