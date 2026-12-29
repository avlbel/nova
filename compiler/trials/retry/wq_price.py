"""Charge the complete numerator even when the denominator is zero."""
from argparse import ArgumentParser
import json
from pathlib import Path

from cards import FORMS
from wq_corpus import transcript
from forge import BASE
from records import count, save_csv, table
from scoring import cells
from wq_seal import verify

LIMIT = 32768
THRESHOLDS = (110,125,150)


def joins(actions, details, gates):
    index = {(r["task"],r["block"],r["name"],r["base"]):r for r in gates}
    for r, entry in zip(actions, details, strict=True):
        t = r["task"]
        assert t == entry["task"] and r["seat"] == entry["seat"]
        name = "n"+entry["sha"][:16]
        result = {**r, **entry}
        result["both_correct"] = entry["initial"] * entry["correct"]
        for limit in THRESHOLDS:
            for field in ("worst", "orders"):
                ok = bool(entry["correct"])
                for label,a in zip(("first", "both"), BASE[t]):
                    if ok:
                        gate = index[t,r["block"],name,a]
                        ok = gate[field] <= limit / 100 and 0 < gate["peak"] <= LIMIT
                    result[f"{label}_{field}_{limit}"] = int(ok)
        yield result


def sections(rows):
    yield "all", rows
    for task in "WQ":
        yield task, [r for r in rows if r["task"] == task]
    for order in ("WQ", "QW"):
        yield order, [r for r in rows if r["order"] == order]
    for block in range(6):
        yield f"omit{block}", [r for r in rows if r["block"] != block]


def passes(full, candidate):
    cost, n = full
    new, got = candidate
    return n > 0 and got >= n and 100*new*n <= 95*cost*got


def compare(rows):
    for focus, group in sections(rows):
        for metric in ("correct", "both_correct", "initial", "initial_try", "final_try",
                       *(f"{label}_{field}_{n}" for n in THRESHOLDS
                         for field in ("worst", "orders") for label in ("first", "both"))):
            full = None
            for mode in FORMS:
                subset = [r for r in group if r["mode"] == mode]
                price2 = sum(r["input2"]+r["output2"] for r in subset)
                successes = sum(r[metric] for r in subset)
                if mode == "full":
                    full = price2, successes
                cost, n = full
                saving = 1 - price2*n/(cost*successes) if n*successes else ""
                yield dict(scope=focus, metric=metric, mode=mode, total2=price2, success=successes,
                           tries=len(subset), price=price2/(2*successes) if successes else "",
                           saving=saving, passes=int(passes(full, (price2,successes))))


def certify(comparisons, quality):
    results = {}
    for mode in FORMS[1:]:
        def good(metric):
            tests = [r["passes"] for r in comparisons if r["metric"] == metric and r["mode"] == mode]
            return len(tests) == 11 and all(tests)
        results[mode] = {label: bool(all(quality.values()) and good("correct") and good(label+"_worst_110"))
                         for label in ("first", "both")}
    return results


def main():
    parser = ArgumentParser()
    parser.add_argument("checks", type=Path)
    parser.add_argument("measures", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    verify()
    accepted, details = transcript(args.checks)
    actions = list(count())
    for folder, filename, data in [(args.checks, "actions", actions), (args.measures, "result", details)]:
        assert table(folder / (filename+".csv")) == [{k:str(v) for k,v in row.items()} for row in data]
    stats, gates, quality = cells(args.measures, accepted)
    quality["complete"] = len(actions) == 48 and all(r["complete"] and r["stale"] == 1
                                                      and not r["denied"] for r in actions)
    rows = list(joins(actions, details, gates))
    comparisons = list(compare(rows))
    args.output.mkdir()
    for title, data in [("cells", stats), ("gates", gates), ("per_task", rows), ("price", comparisons)]:
        save_csv(args.output / (title+".csv"), data)
    report = dict(quality=quality, recommend=certify(comparisons,quality))
    print(json.dumps(report, indent=1))
    (args.output / "decisions.json").write_text(json.dumps(report, indent=1)+"\n")


if __name__ == "__main__":
    main()
