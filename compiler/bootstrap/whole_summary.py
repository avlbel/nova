"""Reproduce the B4 --places or --arrays tables from a complete, verified run."""

from argparse import ArgumentParser
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from statistics import median

import tree_time


def read(folder, keys=tree_time.WITH_PLACES):
    # Check source hashes, schedule, status digests, iterations and row count.
    with redirect_stdout(StringIO()):
        tree_time.verify(folder, tree_time.ROUNDS, keys)
    env = json.loads((folder / "host.json").read_text())
    data = defaultdict(list)
    with (folder / "run.csv").open() as src:
        for row in csv.DictReader(src):
            key = row["stage"], row["order"], row["case"], row["key"]
            unit = int(row["reps"]) * 1_000_000
            metrics = [int(row[k]) / unit for k in ("ns", "raw_ns", "transfer_ns")]
            data[key].append((*metrics, int(row["rss_kib"])))
    return env, data


def paired(a, b, field):
    return median(x[field] / y[field] for x, y in zip(a, b, strict=True))


def comparison(data, cases, stage, variant, base):
    times, rss, warnings = [], [], []
    for case in cases:
        both = []
        for order in ("ab", "ba"):
            a = data[stage, order, case, variant]
            b = data[stage, order, case, base]
            both.append(paired(a, b, 0))
            rss.append(paired(a, b, 3))
        times.extend(both)
        if min(both) > 1.10:
            warnings.append(case)
    flags = ", ".join(warnings) or "—"
    print(
        f"| {stage} | {variant} / {base} | {min(times):.4f} | {median(times):.4f} | "
        f"{max(times):.4f} | {median(rss):.3f} | {flags} |"
    )


def installation_gate(data, docs):
    """Report each decision using unrounded paired ratios."""
    print("GATE hot time RSS")
    failures = []
    for suffix in ("", "-clang"):
        for stage in ("hot", "cli"):
            for name in docs:
                times = []
                for order in ("ab", "ba"):
                    new = data[stage, order, name, "places" + suffix]
                    old = data[stage, order, name, "classic" + suffix]
                    t = paired(new, old, 0)
                    times.append(t)
                    if stage == "hot" and name in ("program", "emit"):
                        rss = paired(new, old, 3)
                        print("places" + suffix, name, order, f"{t:.5f}", f"{rss:.5f}")
                        if t > 0.95 or rss > 1:
                            failures.append((name, suffix, order))
                if name not in ("early", "bad4096") and min(times) > 1.10:
                    failures.append((name, suffix, stage))
    print("failed groups", failures)
    return not failures


def table(folder, arrays=False, stream=False, installed=False):
    keys = tree_time.WITH_ARRAYS if arrays else tree_time.WITH_PLACES
    if stream:
        keys = tree_time.WITH_STREAM
    if installed:
        keys = tree_time.WITH_INSTALLED
    env, data = read(folder, keys)
    pairs = [("places", "push"), ("push", "python"), ("places", "python")]
    if arrays:
        stages = ["readers", "forward", "stores", "push", "places"]
        pairs = list(zip(stages[1:], stages[:-1], strict=True))
        pairs.extend((stage, "python") for stage in stages)
    if stream:
        pairs = [
            ("both", "places"), ("direct", "places"), ("both", "direct"),
            ("places", "python"), ("both", "python"),
        ]
    if installed:
        pairs = [("places", "classic"), ("places", "python"), ("classic", "python")]
    print("BUILD")
    for variant, ns, size in env["build"]:
        print(f"| {variant} | {ns / 1e9:.2f} | {size} |")
    print("RATIOS")
    for stage in ("hot", "cli"):
        for work, base in pairs:
            for suffix in ("", "-clang"):
                ref = base if base == "python" else base + suffix
                comparison(data, env["docs"], stage, work + suffix, ref)
    print("EMIT")
    for case in ("emit", "small"):
        for variant in keys:
            cells = []
            for stage in ("hot", "cli"):
                for order in ("ab", "ba"):
                    rows = data[stage, order, case, variant]
                    cells.append(f"{median(r[0] for r in rows):.4f}")
            print(f"| {case} | {variant} | {' | '.join(cells)} |")
    print("ADAPTER")
    for case in ("emit", "program", "small", "early"):
        for variant in ("places", "places-clang"):
            cells = []
            for order in ("ab", "ba"):
                rows = data["hot", order, case, variant]
                for field in (1, 2):
                    cells.append(f"{median(r[field] for r in rows):.5f}")
            print(f"| {case} | {variant} | {' | '.join(cells)} |")
    print("PEAK", max(r[3] for group in data.values() for r in group))
    if installed:
        installation_gate(data, env["docs"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--arrays", action="store_true")
    mode.add_argument("--stream", action="store_true")
    mode.add_argument("--installed", action="store_true")
    args = opt.parse_args()
    table(args.folder, args.arrays, args.stream, args.installed)
