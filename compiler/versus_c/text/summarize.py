"""Show median per-call times, paired ratios and process peaks."""

import csv
from collections import defaultdict
from statistics import median

from experiment import PLANS, documents, prepare

modes = ["inline", "offsets", "c", "reuse", "cpp", "rust", "goose"]


def summarize():
    groups = defaultdict(lambda: defaultdict(dict))
    with open("measurements.csv") as f:
        for record in csv.DictReader(f):
            runs = groups[record["kind"], record["plan"]][record["mode"]]
            r = int(record["round"])
            assert r not in runs
            runs[r] = {
                k: int(v)
                for k, v in record.items()
                if k not in ("kind", "plan", "mode")
            }
    assert len(groups) == 9
    fixtures = {k: rows for k, _, rows in documents()}
    for case, group in groups.items():
        kind, plan = case
        auto = PLANS[plan].select()
        assert set(group) == set(modes)
        for runs in group.values():
            assert set(runs) == set(range(21))
        for r in range(21):
            expected = prepare(fixtures[kind], plan, 9123 + r)[2]
            for mode, runs in group.items():
                assert runs[r]["hash"] == expected
                assert runs[r]["auto"] == int(mode == auto)
                assert runs[r]["reps"] == (4 if kind == "text" else 10)
                assert runs[r]["total_ns"] >= runs[r]["build_ns"] + runs[r]["read_ns"]
            assert group["reuse"][r]["storage"] == group["offsets"][r]["storage"]
            assert group["goose"][r]["storage"] == group["inline"][r]["storage"] + (
                0 if plan == "scan" else 8 * len(fixtures[kind])
            )
            assert sum(runs[r]["auto"] for runs in group.values()) == 1
        print(*case)
        times = {}
        for m in modes:
            runs = group[m]

            def series(k, runs=runs):
                return [runs[r][k] / runs[r]["reps"] / 1000 for r in range(21)]

            times[m] = series("total_ns")
            print(
                m,
                "*" if runs[0]["auto"] else "-",
                *[
                    round(median(series(k)), 2)
                    for k in ("build_ns", "read_ns", "total_ns")
                ],
                runs[0]["storage"],
                median(x["peak_kib"] for x in runs.values()),
            )
        ratios = [x / y for x, y in zip(times["inline"], times["offsets"])]
        print(
            "inline/offsets",
            round(median(ratios), 3),
            "inline wins",
            sum(r < 1 for r in ratios),
        )


if __name__ == "__main__":
    print("mode auto build_us read_us total_us storage_B peak_KiB")
    summarize()
