import csv
from statistics import median, quantiles
from collections import defaultdict


def summarize(path):
    groups = defaultdict(dict)
    for row in csv.DictReader(open(path + ".csv")):
        groups[row["task"], row["width"]].setdefault(row["mode"], {})[row["round"]] = (
            row
        )
    for group, modes in groups.items():
        print(path, group)
        for mode, data in sorted(modes.items()):
            base = mode.split("_")[0] + "_reuse" if path == "lines" else "nova"
            times = [int(r["ns"]) for r in data.values()]
            print(
                mode,
                round(median(times) / 1e6, 3),
                *[
                    median(int(r[k]) for r in data.values())
                    for k in ["init_kib", "rss_kib", "hwm_kib"]
                ],
                end=" ",
            )
            for b in dict.fromkeys(
                [base] + (["goose", "version"] if group[0] == "cache" else [])
            ):
                ratios = [
                    100 * (int(r["ns"]) / int(modes[b][j]["ns"]) - 1)
                    for j, r in data.items()
                ]
                q = quantiles(ratios, n=4)
                print(
                    b,
                    round(median(ratios), 2),
                    [round(q[i], 2) for i in (0, 2)],
                    sum(x < 0 for x in ratios),
                    end=" ",
                )
            print()


if __name__ == "__main__":
    for p in ["store", "lines", "extra"]:
        summarize(p)
