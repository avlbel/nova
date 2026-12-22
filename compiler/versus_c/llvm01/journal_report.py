"""Recompute paired results. Never discard an outlier or substitute an unpaired ratio."""

from collections import defaultdict
from statistics import median, quantiles

from journal_build import LINKS, MODES, runtime
from journal_data import FORMATS, LIMIT


def pct(x):
    return round(100 * (x - 1), 2)


def stats(rows, field):
    vals = [int(row["B" + field]) / int(row["A" + field]) for row in rows]
    half = len(rows) // 2
    q1, m, q3 = quantiles(vals, method="inclusive")
    by_order = [
        median(v for r, v in zip(rows, vals) if r["order"] == order)
        for order in ("AB", "BA")
    ]
    return [m, *by_order, median(vals[:half]), median(vals[half:]), q1, q3], sum(
        v < 1 for v in vals
    )


def report(folder, schedule, rounds):
    def read(name):
        return runtime.read(folder / (name + ".csv"))

    inputs = {s["key"]: s for s in read("inputs")}
    builds = {(s["mode"], s["link"]): s for s in read("builds")}
    costs = read("costs")
    cells = defaultdict(list)
    peaks = defaultdict(int)
    assert len(inputs) == 16 and len(builds) == 12 and len(costs) == 36
    for row, expected in zip(read("timing"), schedule(inputs), strict=True):
        assert (
            int(row["round"]),
            row["key"],
            row["link"],
            row["ref"],
            row["order"],
        ) == expected
        _, key, link, ref, _ = expected
        cells[link, key, ref].append(row)
        for side, mode in [("A", ref), ("B", "solo")]:
            assert int(row[side + "full"]) > int(row[side + "kernel"]) > 0
            peaks[mode, link] = max(peaks[mode, link], int(row[side + "rss"]))
    print("build: ELF bytes, entry, loop, RSS KiB, median filter and total build ms")
    for pair, b in builds.items():
        c = [r for r in costs if (r["mode"], r["link"]) == pair]
        assert len(c) == 3
        total = [sum(int(r[k]) for k in ("filter_ns", "host_ns", "link_ns")) for r in c]
        print(
            *pair,
            b["size"],
            b["entry"],
            b["loop"],
            peaks[pair],
            round(median(int(r["filter_ns"]) for r in c) / 1e6, 2),
            round(median(total) / 1e6, 2),
        )
    print("cell: [median AB BA early late Q1 Q3] % wins A_ns B_ns")
    groups = defaultdict(list)
    noise = defaultdict(int)
    share = defaultdict(list)
    for (link, key, ref), rows in sorted(cells.items()):
        s = inputs[key]
        assert (
            len(rows) == rounds and sum(r["order"] == "AB" for r in rows) == rounds // 2
        )
        if ref == "llvm":
            share[link, int(s["n"]), s["fmt"]].append(
                median(int(r["Akernel"]) / int(r["Afull"]) for r in rows)
            )
        for field in ("kernel", "full"):
            ratios, wins = stats(rows, field)
            groups[link, int(s["n"]), s["fmt"], ref, field].append(ratios)
            flag = ref == "solo" and not 0.95 <= ratios[0] <= 1.05
            noise[field] += int(flag)
            print(
                link,
                key,
                ref,
                field,
                list(map(pct, ratios)),
                wins,
                *[median(int(r[p + field]) for r in rows) for p in "AB"],
                "noise" if flag else "",
            )
    print("self pairs beyond 5%", dict(noise))
    print("groups: median change vs", *MODES)
    passed = True
    for link in LINKS:
        for n in (4096, LIMIT):
            for fmt in FORMATS:
                print(
                    link,
                    n,
                    fmt,
                    "stock kernel share %",
                    round(100 * median(share[link, n, fmt]), 2),
                )
                for field in ("kernel", "full"):
                    xs = [groups[link, n, fmt, ref, field] for ref in MODES]
                    assert all(len(g) == 4 for g in xs)
                    print(
                        link, n, fmt, field, *[pct(median(r[0] for r in g)) for g in xs]
                    )
        llvm = groups[link, LIMIT, "bin", "llvm", "full"]
        splits = [median(col) for col in zip(*llvm)][:5]
        worst = max(r[0] for r in llvm)
        c = max(r[0] for r in groups[link, LIMIT, "bin", "c", "full"])
        size = int(builds["solo", link]["size"]) / int(builds["llvm", link]["size"])
        ok = (
            splits[0] <= 0.95
            and max(splits[1:]) < 1
            and worst <= 1.05
            and c <= 1.10
            and 0 < peaks["solo", link] <= 32768
            and size <= 1.1
        )
        print(
            link,
            "gate",
            ok,
            "splits",
            list(map(pct, splits)),
            "worst LLVM C",
            pct(worst),
            pct(c),
            "ELF",
            pct(size),
        )
        passed &= ok
    print("both linkers passed", passed)
