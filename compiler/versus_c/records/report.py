"""Direct paired tests for each size. Keep partial coverage separate."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline.report import ratios, band, load
from versus_c.records.bench import suite
from versus_c.records.domain import HERE, ORDERS, SIZES


def measure(groups, case, tool, n, a, b):
    rows = [groups[case, tool, f"{n}-{order}", a, b] for order in ORDERS]
    q = [ratios(group) for group in rows]
    return [v[0] for v in q], [x for v in q for x in v[1:]], max(r[4] for g in rows for r in g)


def table(study, folder, modes, sizes=SIZES, baseline="base", verbose=False):
    groups = load(study, folder)
    passed = {}
    for case, config in study.cases.items():
        for tool in ("gcc", "clang"):
            for n in sizes:
                for mode in modes:
                    c, splits, peak = measure(groups, case, tool, n, "c", mode)
                    reg, sub, mem = measure(groups, case, tool, n, baseline, mode)
                    good = max(c) <= 1.10 and max(reg) <= 1.10 and max(peak, mem) <= 32768
                    passed[case, tool, n, mode] = good
                    print(
                        case,
                        tool,
                        n,
                        mode,
                        "C",
                        band(c),
                        "base",
                        band(reg),
                        "max subgroups",
                        round(max(splits), 4),
                        round(max(sub), 4),
                        "peak",
                        max(peak, mem),
                        "OK" if good else "FAIL",
                    )
                if verbose:
                    key = f"{n}-shuffle"
                    us = {}
                    for a, b in config.pairs:
                        values, sub, _ = measure(groups, case, tool, n, a, b)
                        if a == "c":
                            times = groups[case, tool, key, a, b]
                            us[b] = round(
                                median(r[1] for r in times) / config.samples[key][2] / 1000, 4
                            )
                        print("contrast", case, tool, n, a, b, band(values), band(sub))
                    print("us", case, tool, n, us)
    controls = [v for (k, t, o, a, b), g in groups.items() if a == b == "c" for v in ratios(g)[:1]]
    print("C self", band(controls))
    for mode in modes:
        for n in sizes:
            cases = {key[0] for key in passed if key[2:] == (n, mode)}
            both = [
                k for k in sorted(cases) if all(passed[k, t, n, mode] for t in ("gcc", "clang"))
            ]
            print(n, mode, "pass on both", both)
    return passed


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    table(suite(), HERE / "native", ("once",), verbose="--details" in sys.argv)
