"""Count cost per final accepted submission, including the cost of retries."""

from collections import Counter
import csv
from pathlib import Path
from statistics import median

rows = [
    r
    for r in csv.DictReader(
        Path(__file__).with_name("scores.csv").read_text().splitlines()
    )
    if r["final"] == "1"
]
for condition in ("four", "one", "zero"):
    group = [r for r in rows if r["style"] == condition]
    print(
        condition, len(group), "first indent", dict(Counter(r["spaces"] for r in group))
    )
    for field in (
        "source_in",
        "input",
        "source_out",
        "output",
        "commands",
        "seconds",
        "prep_us",
        "check_ms",
    ):
        vals = [float(r[field]) for r in group]
        print(field, round(sum(vals), 4), round(median(vals), 4))
    for label, subset in [
        ("all", group),
        ("extra", group),
        ("no wave 4", [r for r in group if not 10 <= int(r["seat"]) <= 12]),
        *(("rep" + v, [r for r in group if r["rep"] == v]) for v in "12"),
        *(("omit " + k, [r for r in group if r["task"] != k]) for k in "ABCD"),
    ]:
        n = sum(r["wrong"] == "0" for r in subset)
        total = sum(
            int(r["input"])
            + int(r["output"])
            + (147 if label == "extra" and r["seat"] == "12" else 0)
            for r in subset
        )
        print(label, n, total, round(total / n, 3) if n else "-")
