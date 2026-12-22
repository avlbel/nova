"""Direct hot-loop alignment versus function alignment and unchanged controls."""

from functools import partial
from statistics import median, quantiles

import align_time as at
from align_time import ct, lt, levels, runtime, vc, vt, KIND
from versus_c.llvm01 import loop_hint, grid_cases as grid, align_limits


class Profile(loop_hint.Profile):
    MODES = (*loop_hint.Profile.MODES, "current")


def gaps(mode):
    if mode == "c":
        return grid.GAPS
    if mode == "aligned":
        return (0, 32)
    return (0,)


class Study(vt.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for mode, kernel in case.kernels.items():
                    for gap in gaps(mode):
                        yield (name, tool, f"{mode}+{gap}"), kernel

    def reference(self, kind, version, rows):
        prior = {
            (r["tool"], r["mode"]): r
            for r in runtime.read(runtime.HERE / "align_time19/builds.csv")
        }
        align = {
            r["mode"]: r
            for r in runtime.read(runtime.HERE / "loop_probe19.csv")
            if r["module"] == "solo"
        }
        seen = {}
        for row in rows:
            mode = row["base"]
            if mode in ("entry64", "loop64"):
                ref = align[mode]
                assert all(
                    row[k] == ref[k] for k in ("source", "payload", "obj", "binary")
                )
                assert int(row["entry"]) == int(ref["entry"])
                assert (int(ref["loop"]) % 64) == (0 if mode == "loop64" else 32)
                position = (int(row["main"]), int(row["entry"]), row["driver_obj"])
                assert seen.setdefault("common", position) == position
            else:
                ref = prior[row["tool"], mode + str(row["gap"])]
                assert all(
                    str(row[k]) == v for k, v in ref.items() if k not in ("ns", "mode")
                )
        assert version == 19 and kind == KIND and "common" in seen


def make(p):
    factory = lt.program(p)
    modes = ("c", *grid.PEERS, "aligned", "entry64", "loop64")
    pairs = tuple((f"{m}+{g}", "loop64+0") for m in modes for g in gaps(m)) + (
        ("entry64+0", "entry64+0"),
    )
    assert len(pairs) == len(set(pairs)) == 15
    case = ct.rk.Case(
        {m: factory(vc.source(KIND, m), m) for m in modes},
        grid.samples(True),
        pairs,
        partial(vt.verify, KIND),
    )
    study = Study({"low": case}, 201451, 32, vc.driver(KIND))
    study.kind, study.version = KIND, 19
    return study


def report(groups):
    data = {k: runtime.ratios(rows) for k, rows in groups.items()}
    print("pairs", sum(map(len, groups.values())))
    print("peak KiB", max(max(p, q) for g in groups.values() for _, _, _, p, q in g))
    controls = [v[0] for k, v in data.items() if k[3] == k[4]]
    print("noise", sum(not 0.95 <= v <= 1.05 for v in controls), "/", len(controls))
    for mode in ("c", *grid.PEERS, "aligned+0", "aligned+32", "entry64"):
        names = {mode} if "+" in mode else {f"{mode}+{g}" for g in gaps(mode)}
        cells = {k: v for k, v in data.items() if k[3] in names and k[3] != k[4]}
        assert len(cells) == 36 * len(names)
        ratios = [v[0] for v in cells.values()]
        worst = max(cells, key=lambda k: cells[k][0])
        violations = align_limits.violations(
            "current" if mode == "quad" else mode, ratios
        )
        print(
            mode,
            "median",
            at.pct(median(ratios)),
            "worst",
            worst[1:4],
            list(map(at.pct, cells[worst])),
            "violations",
            violations,
        )
    orders = grid.samples(True)
    print(
        "within110",
        sum(
            max(data["low", tool, order, f"c+{g}", "loop64+0"][0] for g in grid.GAPS)
            <= 1.1
            for tool in runtime.TOOLCHAINS
            for order in orders
        ),
        "/36",
    )
    ok = True
    for tool in runtime.TOOLCHAINS:
        for order in orders:
            if order.endswith("-phase0"):
                k = ("low", tool, order, "entry64+0", "loop64+0")
                ok &= data[k][0] <= 0.90 and max(data[k]) < 1
                quartiles = quantiles(
                    [b / a for a, b, *_ in groups[k]], method="inclusive"
                )
                print(
                    tool,
                    order,
                    list(map(at.pct, data[k])),
                    list(map(at.pct, quartiles)),
                )
    print("phase criterion", ok)


if __name__ == "__main__":
    with levels.profiles(Profile) as p:
        runtime.cli(make(p), runtime.HERE / "hot_loop19", report)
