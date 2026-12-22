"""Paired ratios for the two fixed-driver studies."""

from statistics import median

import runtime
from versus_c.llvm01 import align_limits, grid_cases as grid


def pct(x):
    return round(100 * (x - 1), 3)


def band(values):
    return tuple(map(pct, (min(values), median(values), max(values))))


def geometry(scores):
    def row(tool, order, a, b):
        return scores["low", tool, order, a, b]

    orders = grid.samples(True)
    for order in orders:
        cells = []
        for tool in runtime.TOOLCHAINS:
            for n in grid.NAMES:
                v = [
                    row(tool, order, f"{n}{i}", f"{n}{i + 1}") for i in grid.SLOTS[::2]
                ]
                cells.append((grid.phase_pass(v), median(s[0] for s in v)))
        print(
            "step",
            order,
            "pass",
            sum(ok for ok, _ in cells),
            "/",
            len(cells),
            "range",
            band([x for _, x in cells]),
        )

    for group in ("same", "neighbors", "self"):
        data, exceptions = [], []
        for kind, a, b in grid.contrasts():
            if kind != group:
                continue
            for order in orders:
                both = [row(t, order, a, b) for t in runtime.TOOLCHAINS]
                data.extend(s[0] for s in both)
                if grid.exception(*both):
                    exceptions.append((order, a, b, *[pct(v[0]) for v in both]))
        passed = sum(0.90 <= x <= 1.10 for x in data)
        print(
            group,
            passed,
            "/",
            len(data),
            "within10",
            band(data),
            "exceptions",
            len(exceptions),
            "pass",
            passed >= 0.95 * len(data) and not exceptions,
        )
        for v in exceptions:
            print("exception", *v)


def peers(scores):
    by_control = {}
    orders = grid.samples(False)
    c_ok = {(tool, order): True for tool in runtime.TOOLCHAINS for order in orders}
    for i in grid.SLOTS:
        failures = []
        for mode in ("c", *grid.PEERS):
            controls = [f"c{j}" for j in grid.GAPS] if mode == "c" else [mode]
            data = {
                k: v
                for k, v in scores.items()
                if k[3] in controls and k[4] == f"solo{i}"
            }
            assert len(data) == 32 * len(controls)
            values = [v[0] for v in data.values()]
            by_control.setdefault(mode, []).extend(values)
            failures.extend((mode, w) for w in align_limits.violations(mode, values))
            worst = max(data, key=lambda k: data[k][0])
            print(
                i, mode, band(values), "worst", worst[1:4], list(map(pct, data[worst]))
            )
            if mode == "c":
                accepted = 0
                for tool, order in c_ok:
                    ok = all(
                        data["low", tool, order, c, f"solo{i}"][0] <= 1.10
                        for c in controls
                    )
                    c_ok[tool, order] &= ok
                    accepted += ok
                print(i, "all C within110", accepted, "/32")
        print(i, "violations", failures)
    for mode, values in by_control.items():
        print("all", mode, band(values), len(values))
    print("all within110", sum(c_ok.values()), "/32")


def report(groups):
    scores = {k: runtime.ratios(g) for k, g in groups.items()}
    print("pairs", sum(map(len, groups.values())))
    print("peak KiB", max(max(p, q) for g in groups.values() for _, _, _, p, q in g))
    controls = [v[0] for k, v in scores.items() if k[3] == k[4]]
    print(
        "noisy",
        sum(not 0.95 <= v <= 1.05 for v in controls),
        "/",
        len(controls),
        band(controls),
    )
    if any(k[3] == "c0" for k in scores):
        peers(scores)
    else:
        geometry(scores)
