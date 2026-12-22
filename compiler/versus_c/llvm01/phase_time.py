"""Recheck the rare transitions at all phases on identical executables."""

from functools import partial
import os

from unroll_time import (
    GAPS,
    KIND,
    Profile,
    ct,
    levels,
    lt,
    matrix,
    pct,
    runtime,
    vc,
    vt,
)
from versus_c.llvm01 import phase_cases as pc


class Study(vt.Study):
    def reference(self, kind, version, builds):
        base = runtime.HERE / f"unroll_quad{version}"
        peers = {
            (row["tool"], row["mode"]): row
            for row in runtime.read(base / "builds.csv")
            if row["case"] == "low"
        }
        for r in builds:
            old = peers[r["tool"], r["mode"]]
            assert all(str(r[k]) == v for k, v in old.items() if k != "ns")
        [original] = [
            r
            for r in runtime.read(base / "inputs.csv")
            if r["case"] == "low" and r["order"] == pc.ORDERS[-1]
        ]
        assert original == {k: str(v) for k, v in list(self.inputs())[-1].items()}


def make(version, p):
    factory = lt.program(p)
    case = ct.rk.Case(
        {m: factory(vc.source(KIND, m), m) for m in pc.MODES},
        pc.samples(),
        tuple(pc.comparisons()),
        partial(vt.verify, KIND),
    )
    study = Study({"low": case}, 201440 + (version == 17), 32, vc.driver(KIND))
    study.kind, study.version = KIND, version
    return study


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    ratios = {key: runtime.ratios(rows) for key, rows in groups.items()}
    for key, values in ratios.items():
        if key[3] == key[4] and abs(values[0] - 1) > 0.05:
            print("noise", key, pct(values[0]))
    print(
        "peak KiB", max(max(a, b) for rows in groups.values() for _, _, _, a, b in rows)
    )
    for tool in runtime.TOOLCHAINS:
        for j in GAPS:
            scores = [
                ratios["low", tool, order, f"current{j}", f"quad{j}"]
                for order in pc.ORDERS
            ]
            span, stable = matrix.effect(scores)
            print(
                tool,
                j,
                "quad/current",
                [pct(x[0]) for x in scores],
                "spread",
                round(100 * span, 2),
                "stable",
                stable,
            )
            for mode in ("current", "quad"):
                worst = [
                    max(
                        ratios["low", tool, order, f"c{i}", f"{mode}{j}"][0]
                        for i in GAPS
                    )
                    for order in pc.ORDERS
                ]
                print(tool, j, mode, "worst vs C", list(map(pct, worst)))


if __name__ == "__main__":
    version = int(os.getenv("LEVEL_VERSION", "19"))
    if version not in (17, 19):
        raise ValueError(version)
    with levels.profiles(Profile) as p:
        runtime.cli(make(version, p), runtime.HERE / f"phase{version}", report)
