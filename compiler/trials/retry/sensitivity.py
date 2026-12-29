"""Descriptive only. No selection by time, mode or sign of the token savings."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median

from cards import FORMS, schedule
from records import LIVE, read_log, table
from wq_price import compare


def report(rows):
    for form in FORMS:
        sessions = [read_log(LIVE, k) for k, (_, _, mode) in schedule().items() if mode == form]
        seconds = [(x[-1]["end"]-x[0]["start"])/1e9 for x in sessions]
        desk = [sum(e["end"]-e["start"] for e in x)/1e9 for x in sessions]
        group = [r for r in rows if r["mode"] == form]
        pairs = sum(all(r["correct"] for r in group if r["seat"] == k)
                    for k, (_, _, mode) in schedule().items() if mode == form)
        print(form, "seconds & in commands", round(median(seconds),3), round(median(desk),3),
              "pairs", pairs, "errors", sum(r["errors"] for r in group))
    for label in ("usual", "first", "skip"):
        copy = []
        for r in rows:
            extra = r["extra2"]
            diff = (0 if label == "usual" else
                    extra if label == "first" and r["task"] == r["order"][0] else -extra)
            copy.append(dict(r, input2=r["input2"]+diff))
        comparisons = list(compare(copy))
        for mode in FORMS[1:]:
            ratios = {r["scope"]: r["saving"] for r in comparisons
                      if r["mode"] == mode and r["metric"] == "correct"}
            worst = min(ratios.values()) if all(v != "" for v in ratios.values()) else ""
            print(label, mode, "all W Q min",
                  *[f"{100*v:.2f}" if v != "" else "-" for v in [ratios["all"],ratios["W"],ratios["Q"],worst]])


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("data", type=Path)
    args = p.parse_args()
    report([{k:int(v) if v.isdigit() else v for k,v in row.items()}
            for row in table(args.data / "per_task.csv")])
