"""Recompute the two D120 decisions from raw observations without dropping cells."""

from collections import defaultdict
import json
from statistics import median

from direct_build import LINKS, MODES, runtime
from journal_data import LIMIT
from journal_report import pct, stats


def summarize(folder, schedule, seed, rounds, modes):
    def read(name):
        return runtime.read(folder / (name + ".csv"))

    env = json.loads((folder / "env.json").read_text())
    assert (env["seed"], env["rounds"]) == (seed, rounds)
    inputs = {s["key"]: s for s in read("inputs")}
    builds = {(s["mode"], s["link"]): s for s in read("builds")}
    costs = read("costs")
    cells = defaultdict(list)
    peaks = defaultdict(int)
    assert (
        len(inputs) == 16
        and len(builds) == len(modes) * 2
        and len(costs) == 3 * len(builds)
    )
    for row, expected in zip(read("timing"), schedule(inputs, seed), strict=True):
        pair = row["a"], row["b"]
        assert (
            int(row["round"]),
            row["key"],
            row["link"],
            pair,
            row["order"],
        ) == expected
        _, key, link, _, _ = expected
        cells[link, key, pair].append(row)
        for side, mode in zip("AB", pair, strict=True):
            assert int(row[side + "full"]) > int(row[side + "kernel"]) > 0
            assert int(row[side + "rss"]) > 0
            peaks[mode, link] = max(peaks[mode, link], int(row[side + "rss"]))
    print("build: ELF bytes entry length peak KiB module and total ms")
    for pair, b in builds.items():
        c = [r for r in costs if (r["mode"], r["link"]) == pair]
        assert len(c) == 3
        total = [sum(int(r[k]) for k in ("module_ns", "host_ns", "link_ns")) for r in c]
        print(
            *pair,
            b["size"],
            b["entry"],
            b["length"],
            peaks.get(pair, "-"),
            round(median(int(r["module_ns"]) for r in c) / 1e6, 2),
            round(median(total) / 1e6, 2),
        )
    print("cell: [median AB BA early late Q1 Q3] % wins A_ns B_ns")
    groups = defaultdict(list)
    noise = defaultdict(int)
    for (link, key, pair), rows in sorted(cells.items()):
        s = inputs[key]
        assert (
            len(rows) == rounds and sum(r["order"] == "AB" for r in rows) == rounds // 2
        )
        for field in ("kernel", "full"):
            if field == "kernel" and "orig" in pair:
                continue  # the historical clock only includes the filter
            ratios, wins = stats(rows, field)
            groups[link, int(s["n"]), s["fmt"], pair, field].append(ratios)
            flag = pair[0] == pair[1] and not 0.95 <= ratios[0] <= 1.05
            noise[field] += int(flag)
            print(
                link,
                key,
                *pair,
                field,
                list(map(pct, ratios)),
                wins,
                *[median(int(r[p + field]) for r in rows) for p in "AB"],
                "noise" if flag else "",
            )
    print("self pairs beyond 5%", dict(noise))
    for (link, n, fmt, pair, field), g in sorted(groups.items()):
        assert len(g) == 4
        print(
            "group",
            link,
            n,
            fmt,
            *pair,
            field,
            pct(median(r[0] for r in g)),
            pct(max(r[0] for r in g)),
        )
    return groups, builds, peaks


def report(folder, schedule, seed, rounds):
    groups, _, peaks = summarize(folder, schedule, seed, rounds, MODES)
    for a, b in (("solo", "c"), ("orig", "c"), ("c", "nova")):
        passed = True
        for link in LINKS:
            cells = groups[link, LIMIT, "bin", (a, b), "full"]
            splits = [median(col) for col in zip(*cells)][:5]
            worst = max(r[0] for r in cells)
            ok = (
                worst <= 1.1
                if b == "nova"
                else splits[0] <= 0.95 and max(splits[1:]) < 1 and worst <= 1.05
            )
            ok &= peaks[b, link] <= 32768
            print(
                link,
                a,
                b,
                "gate",
                ok,
                "splits",
                list(map(pct, splits)),
                "worst",
                pct(worst),
            )
            passed &= ok
        print(a, b, "both linkers passed", passed)
