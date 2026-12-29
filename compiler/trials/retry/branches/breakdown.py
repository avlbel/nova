"""Descriptive statistics only. Run after outcome.py or replica.py score."""
from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
from statistics import median

from round import MODES
from records import table


def describe(folder):
    results = folder / "score"
    people = table(results / "people.csv")
    assert len(people) == 36
    summed = ("first", "pre", "updated", "correct", "actions", "edits", "errors", "error_tokens",
              "input", "output", "tokens", "extra", "fixed_base", "fixed_elseif",
              "first_c_110", "both_c_110", "orders_110", "both_c_125", "both_c_150")
    print("mode", *summed, "s", "desk_s", "without_extra", "groups_with_extra")
    groups = {}
    for mode in MODES:
        groups[mode] = group = [r for r in people if r["mode"] == mode]
        assert len(group) == 18
        print(mode, *(sum(int(r[k]) for r in group) for k in summed),
              *("%.3f" % (median(int(r[k]) for r in group)/1e9) for k in ("interval_ns","desk_ns")),
              sum(int(r["tokens"])-int(r["extra"]) for r in group),
              sum(int(r["extra"]) > 0 for r in group))
    def savings(rows, field):
        a,b = [sum(field(r) for r in rows if r["mode"] == v) for v in MODES]
        return a-b, round(100*(1-b/a), 4)
    for block in ("all", *map(str,range(6))):
        rows = [r for r in people if block=="all" or r["block"]==block]
        print(block, "saved", *savings(rows, lambda r:int(r["tokens"])), "without_extra",
              *savings(rows, lambda r:int(r["tokens"])-int(r["extra"])))
    attempts = table(folder/"checks/attempts.csv")
    first = [r for r in attempts if r["phase"]=="first" and r["attempt"]=="1"]
    assert len(first) == 36
    valid = [r for r in first if r["c"]]
    changed = [r for r in valid if r["base"]!=r["elseif"]]
    print("first with C", len(valid), "changed", len(changed), "unique", len({r["sha"] for r in changed}))
    builds = defaultdict(list)
    for path in sorted((folder/"runs").glob("builds-*.csv")):
        for r in table(path):
            builds["nova" if r["source"] else r["name"]].append(r)
    print("name base cells pairs min median max worst_order KiB files elf med_bytes med_build_ms")
    summaries = defaultdict(list)
    for r in table(results/"cells.csv"):
        key = "nova" if r["names"].startswith("n") else r["names"]
        summaries[key,r["base"]].append(r)
    for (name,base), rows in sorted(summaries.items()):
        entries = builds[name]
        r = [float(row["ratio"]) for row in rows]
        worst = max(float(row[k]) for row in rows for k in ("ab","ba"))
        peak = max(int(row["peak"]) for row in table(results/"variants.csv")
                   if row["base"]==base and (row["name"].startswith("n") if name=="nova" else row["name"]==name))
        print(name, base, len(r), sum(int(row["pairs"]) for row in rows),
              *("%.4f" % x for x in (min(r),median(r),max(r),worst)), peak, len(entries)//2,
              len({row["sha"] for row in entries}), median(int(row["bytes"]) for row in entries),
              "%.2f" % (median(int(row["build_ns"]) for row in entries)/1e6))


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    describe(opt.folder)
