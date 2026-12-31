"""Follow the two frozen A11 target modules through the A6 gates."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from task import LAB, MODES
from prepare import goal
from prices import correct, joined, price
from measure import BASES, KINDS, N, digest, manual, run, series
from audit import emit, summarize

SEEDS = (31172, 31173)
LABEL = "repaired"


def reference():
    files = LAB / "clients/verified.jsonl"
    baseline = {(row["task"], row["variant"]): row["sha256"]
                for row in map(json.loads, files.read_text().splitlines())
                if row["task"] in ("N", "W") and row["variant"] in BASES}
    assert len(baseline) == 4
    return baseline


def assigned():
    hashes = reference()
    hashes.update({(k, LABEL): value for k, value in correct().items()})
    return hashes


def collect(directory, stream):
    hashes = assigned()
    sources = {t: goal(t) for t in correct()}

    def compile_one(task, tag, dest):
        if tag in BASES:
            manual(task, tag, dest)
        else:
            assert tag == LABEL
            assert not run([stream, "-o", dest, "-"], input=sources[task])

    with TemporaryDirectory() as work:
        kit = digest((stream.parents[1] / "lib/SHA256SUMS").read_bytes())
        series(Path(work), directory, list(hashes), compile_one, seeds=SEEDS, verified=hashes,
               extra=dict(owner=kit, modules={k: digest(v) for k, v in sources.items()}))


def verify(directory, hashes, seeds):
    facts, stats = summarize(directory, list(hashes), seeds=seeds)
    assert all(r["sha256"] == hashes[r["task"], r["variant"]] for r in facts)
    for i in range(1, len(seeds) + 1):
        first = json.loads((directory / str(i) / "warm.json").read_text())
        peak = {(r["task"], r["variant"], r["kind"]): r["rss"] for r in first}
        assert all(r["ns"] > 0 and r["rss"] > 0 for r in first)
        assert len(first) == len(peak) == len(hashes)*len(KINDS)
        for group in stats:
            if group["series"] == i:
                group["warm_rss"] = peak[group["task"], group["variant"], group["kind"]]
    return facts, stats


def summary(facts, stats):
    controls = [g for g in stats if g["control"]]
    failed = [r for r in controls if not .95 <= r["ratio"] <= 1.05]
    print("pairs", len(stats)*N, "self", len(controls)*N, "controls", len(controls),
          "failures", len(failed), "peak KiB",
          max(max(g["warm_rss"], g["a_rss"], g["b_rss"]) for g in stats))
    for r in failed:
        print("control", r["series"], r["task"], r["variant"], r["kind"], round(r["ratio"], 6))
    print("task variant build1_ms build2_ms size text peak_kib max_byte max_wide")
    results = {}
    for task, tag in sorted({(x["task"], x["variant"]) for x in facts}):
        a, b = [f for f in facts if (f["task"], f["variant"]) == (task, tag)]
        test = [g for g in stats if g["task"] == task and g["variant"] == tag]
        peak = max(max(g["warm_rss"], g["b_rss"]) for g in test)
        if tag in BASES:
            peak = max(peak, max(g["a_rss"] for g in stats if g["task"] == task and g["base"] == tag))
            worst = []
        else:
            assert len(test) == len(BASES)*len(KINDS)*2
            worst = [max(g["ratio"] for g in test if g["base"] == base) for base in BASES]
            results[task, tag] = peak, worst
        print(task, tag, round(a["time_ns"]/1e6, 3), round(b["time_ns"]/1e6, 3),
              a["size"], a["text"], peak, *(round(x, 6) for x in worst))
    return results, not failed


def report(results, stable):
    data = list(joined())
    print("interpretation", "see gates" if stable else "descriptive only")
    for threshold in (1.10, 1.25, 1.50):
        for both in (False, True):
            def passed(row):
                if not row["final_ok"]:
                    return False
                peak, worst = results[row["task"], LABEL]
                return peak <= 32768 and (max(worst) if both else worst[0]) <= threshold

            for mode in MODES:
                group = [r for r in data if r["mode"] == mode]
                print(threshold, "both" if both else "byte", mode, *price(group, passed),
                      ",".join(r["seat"] for r in group if passed(r)) or "-")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS runtime.py RUN [--csv|NOVA_STREAM]")
    directory = Path(sys.argv[1])
    if len(sys.argv) == 3 and sys.argv[2] != "--csv":
        collect(directory, Path(sys.argv[2]).absolute())
    else:
        extra = json.loads((directory / "machine.json").read_text())["extra"]
        assert extra["modules"] == {k: digest(goal(k)) for k in correct()}
        builds, stats = verify(directory, assigned(), SEEDS)
        if len(sys.argv) == 3:
            emit(stats)
        else:
            report(*summary(builds, stats))
