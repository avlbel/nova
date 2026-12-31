"""A8. Bind each final module to its checked ELF, time and memory."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from play import ROOT, LAB, unit
from prices import joined, price
from hidden import entries
from measure import BASES, KINDS, N, digest, manual, run, series
from audit import emit, summarize

SEEDS = (31132, 31133)


def assigned():
    sources, hashes = {}, {}
    pool = entries()
    for r in joined():
        if not r["final_ok"]:
            continue
        tag = r["final"][:12]
        key = r["task"], tag
        row = pool[r["task"], r["final"]]
        assert sources.setdefault(key, row) == row
        assert hashes.setdefault(key, r["elf"]) == r["elf"]
    for row in map(json.loads, (LAB / "verified.jsonl").read_text().splitlines()):
        if row["task"] in "NW" and row["variant"] in BASES:
            hashes[row["task"], row["variant"]] = row["sha256"]
    assert len(hashes) == len(sources) + 4
    return sources, hashes


def collect(tool, out):
    sources, hashes = assigned()

    def make(task, tag, exe):
        if tag in BASES:
            manual(task, tag, exe)
        else:
            row = sources[task, tag]
            payload = unit((ROOT / "submissions" / row["file"]).read_bytes(), row["use"])
            assert not run([tool, "-o", exe, "-"], input=payload)

    with TemporaryDirectory() as work:
        kit = digest((tool.parents[1] / "lib/SHA256SUMS").read_bytes())
        series(Path(work), out, list(hashes), make, seeds=SEEDS, verified=hashes,
               extra=dict(owner=kit))


def verified(directory):
    _, hashes = assigned()
    facts, stats = summarize(directory, list(hashes), seeds=SEEDS)
    assert all(r["sha256"] == hashes[r["task"], r["variant"]] for r in facts)
    for i in range(1, len(SEEDS) + 1):
        first = json.loads((directory / str(i) / "warm.json").read_text())
        peak = {(r["task"], r["variant"], r["kind"]): r["rss"] for r in first}
        assert all(r["ns"] > 0 and r["rss"] > 0 for r in first)
        assert len(first) == len(peak) == len(hashes)*len(KINDS)
        for group in stats:
            if group["series"] == i:
                group["warm_rss"] = peak[group["task"], group["variant"], group["kind"]]
    return facts, stats


def report(facts, stats):
    controls = [g for g in stats if g["control"]]
    failed = [r for r in controls if not .95 <= r["ratio"] <= 1.05]
    print("pairs", len(stats)*N, "self", len(controls)*N, "controls", len(controls),
          "failures", len(failed), "peak KiB",
          max(max(g["warm_rss"], g["a_rss"], g["b_rss"]) for g in stats))
    for r in failed:
        print("control", r["series"], r["task"], r["variant"], r["kind"], round(r["ratio"], 6))
    print("task variant build1_ms build2_ms size text peak_kib max_byte max_wide")
    results = {}
    _, hashes = assigned()
    for task, tag in sorted(hashes):
        a, b = [f for f in facts if (f["task"], f["variant"]) == (task, tag)]
        test = [g for g in stats if g["task"] == task and g["variant"] == tag]
        peak = max(max(g["warm_rss"], g["b_rss"]) for g in test)
        if tag in BASES:
            peak = max(peak, max(g["a_rss"] for g in stats if g["task"] == task and g["base"] == tag))
            worst = []
        else:
            assert len(test) == len(BASES)*len(KINDS)*len(SEEDS)
            worst = [max(g["ratio"] for g in test if g["base"] == base) for base in BASES]
            results[task, tag] = peak, worst
        print(task, tag, round(a["time_ns"]/1e6, 3), round(b["time_ns"]/1e6, 3),
              a["size"], a["text"], peak, *(round(x, 6) for x in worst))
    data = list(joined())
    print("interpretation", "descriptive only" if failed or any(r["stopped"] for r in data) else "see gates")
    for limit in (1.10, 1.25, 1.50):
        for both in (False, True):
            def passed(row):
                if not row["final_ok"]:
                    return False
                peak, worst = results[row["task"], row["final"][:12]]
                return peak <= 32768 and (max(worst) if both else worst[0]) <= limit

            for task in ("N", "W", "all"):
                for mode in ("hand", "library"):
                    group = [r for r in data if r["mode"] == mode and
                             (task == "all" or r["task"] == task)]
                    print(limit, "both" if both else "byte", task, mode, *price(group, passed),
                          ",".join(r["seat"] for r in group if passed(r)) or "-")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS runtime.py RUN [--csv|NOVA_STREAM]")
    directory = Path(sys.argv[1])
    if len(sys.argv) == 3 and sys.argv[2] != "--csv":
        collect(Path(sys.argv[2]).absolute(), directory)
    else:
        builds, stats = verified(directory)
        if len(sys.argv) == 3:
            emit(stats)
        else:
            report(builds, stats)
