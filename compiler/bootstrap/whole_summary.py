"""Reproduce the B4 --places tables from a complete, verified run."""

from argparse import ArgumentParser
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from statistics import median

import tree_time


def read(folder):
    # Check source hashes, schedule, status digests, iterations and row count.
    with redirect_stdout(StringIO()):
        tree_time.verify(folder, tree_time.ROUNDS, tree_time.WITH_PLACES)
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


def table(folder):
    env, data = read(folder)
    print("BUILD")
    for variant, ns, size in env["build"]:
        print(f"| {variant} | {ns / 1e9:.2f} | {size} |")
    print("RATIOS")
    for stage in ("hot", "cli"):
        for work, base in (
            ("places", "push"),
            ("push", "python"),
            ("places", "python"),
        ):
            for suffix in ("", "-clang"):
                ref = base if base == "python" else base + suffix
                comparison(data, env["docs"], stage, work + suffix, ref)
    print("EMIT")
    for case in ("emit", "small"):
        for variant in tree_time.WITH_PLACES:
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


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    table(opt.parse_args().folder)
