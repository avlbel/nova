"""Verify the A6 preflight, rebuilds and pair schedule before summing by language."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
import sys

from accept import identities, SEEDS, OTHERS, verified_builds
from audit import summarize, emit
from measure import N, BASES, KINDS
from inputs import TASKS


def verified(folder):
    expected = identities()
    facts, stats = summarize(folder, expected, seeds=SEEDS)
    samples = verified_builds()
    for i in range(1, len(SEEDS) + 1):
        warm = json.loads((folder / str(i) / "warm.json").read_text())
        peak = {(w["task"], w["variant"], w["kind"]): w["rss"] for w in warm}
        assert all(w["ns"] > 0 and w["rss"] > 0 for w in warm)
        assert len(warm) == len(peak) == len(expected) * len(KINDS)
        for group in stats:
            if group["series"] == i:
                group["warm_rss"] = peak[group["task"], group["variant"], group["kind"]]
    assert all(r["sha256"] == samples[r["task"], r["variant"]] for r in facts)
    return facts, stats


def report(facts, stats):
    tags = {*BASES, *OTHERS, "nova", "owner"}
    group = lambda s: s if s in tags else "clients"
    by_name = defaultdict(list)
    by_program = defaultdict(list)
    builds = defaultdict(list)
    for r in stats:
        tag = group(r["variant"])
        by_name[tag].append(r)
        by_program[r["task"], tag, r["kind"]].append(r)
    for r in facts:
        builds[group(r["variant"])].append(r)
    control = [r for r in stats if r["control"]]
    failed = [r for r in control if not .95 <= r["ratio"] <= 1.05]
    print("pairs", len(stats)*N, "self", len(control)*N,
          "failed controls", len(failed), "of", len(control))
    for r in failed:
        print("self", r["series"], r["task"], r["kind"], r["base"], round(r["ratio"], 5))
    print("name runs_built median_build_ms min_text max_text min_size max_size peak_KiB")
    for tag in (*BASES, *OTHERS, "nova", "owner", "clients"):
        b, groups = builds[tag], by_name[tag]
        peak = max(max(g["b_rss"], g["warm_rss"]) for g in groups)
        if tag in BASES:
            peak = max(peak, max(g["a_rss"] for g in stats if g["base"] == tag))
        print(tag, len(b), round(median(r["time_ns"] for r in b)/1e6, 3),
              min(r["text"] for r in b), max(r["text"] for r in b),
              min(r["size"] for r in b), max(r["size"] for r in b),
              peak)
    print("task variant kind groups median_ms median_byte low_byte high_byte median_wide high_wide")
    for task in TASKS:
        main = ("nova", "owner") if task in "WR" else ("clients",)
        for tag in (*BASES, *main, *OTHERS):
            for kind in KINDS:
                groups = by_program[task, tag, kind]
                if tag in BASES:
                    # Self-pairs of each baseline. Keep their timings separate.
                    print(task, tag, kind, len(groups), round(median(
                        g["b_ns"] for g in groups)/1e6, 4), "-", "-", "-", "-", "-")
                    continue
                byte = [r for r in groups if r["base"] == "byte"]
                wide = [r for r in groups if r["base"] == "wide"]
                ratios = [r["ratio"] for r in byte]
                w = [r["ratio"] for r in wide]
                print(task, tag, kind, len(byte), round(median(r["b_ns"] for r in byte)/1e6, 4),
                      *[round(fn(ratios), 4) for fn in (median, min, max)],
                      round(median(w), 4), round(max(w), 4))
    for task in "WR":
        for tag in ("nova", "owner"):
            all_rows = [r for r in by_name[tag] if r["task"] == task]
            rows = [r for r in all_rows if r["base"] == "byte"]
            assert len(rows) == 4
            peak = max(max(g["b_rss"], g["warm_rss"]) for g in all_rows)
            ratio = max(r["ratio"] for r in rows)
            print("gate", task, tag, ratio, peak, 0 < peak <= 32768 and ratio <= 1.10)
    print("recommendation on speed", "blocked" if failed else "see gates")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS evaluate_ports.py RUN [--csv]")
    facts, groups = verified(Path(sys.argv[1]))
    if len(sys.argv) == 3:
        assert sys.argv[2] == "--csv"
        emit(groups)
    else:
        report(facts, groups)
