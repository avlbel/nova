"""Count attempts once, including all failed transmissions in the numerator."""

import csv
from statistics import median
from desk import HERE, tasks

STYLES = ("full", "edit", "numbered")
# Outgoing, incoming outside show/send. No content hints.
EXTRA = {"04": (44, 58), "09": (42, 64)}


def rows():
    with (HERE / "scores.csv").open() as f:
        return list(csv.DictReader(f))


def price(data, passes=lambda r: r["wrong"] == "0", extra=False):
    total = sum(
        int(r["input"])
        + int(r["output"])
        + (sum(EXTRA.get(r["seat"], ())) if extra else 0)
        for r in data
    )
    n = sum(passes(r) for r in data)
    return total, n, round(total / n, 3) if n else None


def summary():
    for style in STYLES:
        attempts = [r for r in rows() if r["style"] == style]
        done = [r for r in attempts if r["final"] == "1"]
        first = [r for r in attempts if r["attempt"] == "1"]
        outside = {(r["task"], r["rep"]) for r in rows() if r["seat"] in EXTRA}
        print(
            style,
            "first",
            price(first),
            "final",
            price(done),
            "extra",
            price(done, extra=True),
            "without",
            price([r for r in done if (r["task"], r["rep"]) not in outside]),
        )
        print(
            "cost",
            *(
                sum(int(r[key]) for r in done)
                for key in ["commands", "input", "output"]
            ),
            "repeat",
            price(done)[0] - price(first)[0],
        )
        print(
            "time",
            median(float(r["seconds"]) for r in done),
            median(float(r["prep_us"]) for r in done),
            median(float(r["check_ms"]) for r in attempts),
        )
        for rep in ("1", "2"):
            print(rep, price([r for r in done if r["rep"] == rep]))
        for k in tasks.FUNCTIONS:
            print(
                k,
                price([r for r in done if r["task"] == k]),
                "omit",
                price([r for r in done if r["task"] != k]),
            )


if __name__ == "__main__":
    summary()
