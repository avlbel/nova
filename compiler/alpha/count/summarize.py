"""Audit preflight and complete schedules before reporting direct pair ratios."""
from collections import defaultdict
import json
from pathlib import Path
import sys

from compare import SEEDS, keys, schedule, tested
from preflight import TARGETS
from audit import emit, summarize
from measure import N, KINDS


def verify(directory):
    expected = tested()
    facts, stats = summarize(directory, keys(), seeds=SEEDS, assign=schedule)
    for r in facts:
        assert r["sha256"] == expected[r["task"], r["variant"]]
    peaks = {}
    for i in range(1, len(SEEDS) + 1):
        rows = json.loads((directory / str(i) / "warm.json").read_text())
        for row in rows:
            key = i, row["task"], row["variant"], row["kind"]
            assert key not in peaks and row["ns"] > 0 and row["rss"] > 0
            peaks[key] = row["rss"]
    assert set(peaks) == {(i, t, tag, k) for i in (1, 2) for t, tag in keys() for k in KINDS}
    for r in stats:
        for column, tag in (("a_rss", "base"), ("b_rss", "variant")):
            key = r["series"], r["task"], r[tag], r["kind"]
            peaks[key] = max(peaks[key], r[column])
    return facts, stats, peaks


def summary(facts, stats, peaks):
    controls = [g for g in stats if g["control"]]
    failures = [r for r in controls if not .95 <= r["ratio"] <= 1.05]
    assert len(controls) == 44 and len(stats) == 216
    print("pairs", len(stats)*N, "self", len(controls)*N, "controls", len(controls),
          "failures", len(failures), "peak KiB", max(peaks.values()))
    for r in failures:
        print("control", r["series"], r["task"], r["variant"], r["kind"],
              round(r["ratio"], 6))
    print("task variant build1_ms build2_ms size text peak_kib")
    for t, tag in keys():
        one, two = [f for f in facts if (f["task"], f["variant"]) == (t, tag)]
        print(t, tag, round(one["time_ns"]/1e6, 3), round(two["time_ns"]/1e6, 3),
              one["size"], one["text"], max(n for (_, task, name, _), n in peaks.items()
                                             if (task, name) == (t, tag)))
    print("task variant base text1 text2 binary1 binary2")
    groups = defaultdict(dict)
    for g in stats:
        if not g["control"]:
            groups[g["task"], g["variant"], g["base"]][g["kind"], g["series"]] = g
    good, c_goal = True, True
    for (task, tag, base), cells in sorted(groups.items()):
        ordered = [cells[k, i] for k in KINDS for i in (1, 2)]
        ratios = [g["ratio"] for g in ordered]
        print(task, tag, base, *[round(x, 5) for x in ratios])
        if tag.endswith("-both"):
            if base.endswith("-plain"):
                for g in ordered:
                    limit = .85 if task == "W" and g["kind"] == "binary" else 1.05
                    good &= g["ratio"] <= limit
            if base == "byte":
                c_goal &= max(ratios) <= 1.10
    assert sum(a.endswith("-both") and b.endswith("-plain")
               for _, a, b in groups) == len(TARGETS)
    ok = 0 < max(peaks.values()) <= 32768
    print("both vs plain", good, "both vs byte", c_goal, "memory", ok,
          "controls", not failures)
    print("flag candidate", good and ok and not failures)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS summarize.py RUN [--csv]")
    facts, stats, peaks = verify(Path(sys.argv[1]))
    if len(sys.argv) == 3:
        assert sys.argv[2] == "--csv"
        emit(stats)
    else:
        summary(facts, stats, peaks)
