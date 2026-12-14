"""Read one complete checks.py CSV from stdin."""
import csv
import statistics as st
import sys

from run import TASKS

rows = list(csv.DictReader(sys.stdin))
names = "A B C S BC D E F malloc".split()
for task in TASKS:
    series = {}
    for name in names:
        times = {int(r["round"]): int(r["warm20_ns"]) / 2e7 for r in rows
                 if r["task"] == task and r["build"] == name}
        if set(times) != set(range(21)):
            raise ValueError((task, name))
        series[name] = [times[i] for i in range(21)]
    print("|", task, "|", " | ".join(f"{st.median(v):.3f}" for v in series.values()), "|")
    for name in names[1:]:
        ratios = [100 * (1 - b/a) for a, b in zip(series["A"], series[name])]
        print(name, *(round(x, 1) for x in st.quantiles(ratios, n=4)), file=sys.stderr)
