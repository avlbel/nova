"""Timed unroll controls with independently shifted C functions."""

from dataclasses import replace
from functools import partial
import json
import os
from statistics import median

import varied_time as vt
from varied_time import GAPS, ct, levels, lt, runtime, vc
from versus_c.llvm01 import unroll, unroll_matrix as matrix

CONTROLS = (*vt.MODES, "joint", "current")
KIND = "adjacent"


class Profile(unroll.Profile):
    MODES = (*unroll.Profile.MODES, "route", "joint")


class Study(vt.Study):
    def metadata(self, cpu):
        return dict(super().metadata(cpu), variant=self.variant)

    def reference(self, kind, version, builds):
        # The focus series is a strict subset of the previous control matrix.
        previous = runtime.HERE / f"neighbor_current{version}"
        peers = {
            (r["case"], r["tool"], r["mode"]): r
            for r in runtime.read(previous / "builds.csv")
        }
        costs = {
            r["mode"]: r
            for r in runtime.read(runtime.HERE / f"unroll_cost{version}/builds.csv")
            if r["module"] == kind
        }
        offsets = {}
        for r in builds:
            mode, gap = r["base"], int(r["gap"])
            assert r["mode"] == f"{mode}{gap}" and gap in GAPS
            key = r["case"], r["tool"], r["mode"]
            if mode not in unroll.CANDIDATES:
                assert all(str(r[k]) == v for k, v in peers[key].items() if k != "ns")
            else:
                ref = peers[r["case"], r["tool"], f"current{gap}"]
                assert all(
                    str(r[k]) == ref[k]
                    for k in ("entry", "driver_obj", "main", "source")
                )
                assert int(r["actual"]) == gap
                assert (r["payload"], r["obj"]) == (
                    costs[mode]["ir"],
                    costs[mode]["obj"],
                )
            pos = int(r["entry"])
            assert pos - offsets.setdefault((r["tool"], mode), pos) == int(r["actual"])

    def replay(self, root):
        groups = super().replay(root)
        assert json.loads((root / "env.json").read_text())["variant"] == self.variant
        rows = runtime.read(runtime.HERE / f"neighbor_current{self.version}/inputs.csv")
        if self.variant == "focus":
            rows = [
                r for r in rows if r["case"] == "half" and r["order"] == matrix.FOCUS
            ]
        assert runtime.read(root / "inputs.csv") == rows
        return groups


def make(target, version, p):
    focus = target == "focus"
    if focus:
        modes = ("c", *matrix.VARIANTS)
        pairs, seed, rounds = matrix.focus, 201432 + (version == 17), 80
    else:
        modes = (*CONTROLS, target)
        pairs = partial(matrix.comparisons, target, CONTROLS)
        seed = 201434 + unroll.CANDIDATES.index(target) + 2 * (version == 17)
        rounds = 32
    cases = {}
    for name, density in ct.TASKS.items():
        if focus and name != "half":
            continue
        case = vt.workload(KIND, density, lt.program(p), modes=modes, comparisons=pairs)
        if focus:
            case = replace(case, samples={matrix.FOCUS: case.samples[matrix.FOCUS]})
        cases[name] = case
    study = Study(cases, seed, rounds, vc.driver(KIND))
    study.kind, study.version, study.variant = KIND, version, target
    return study


def pct(x):
    return round(100 * (x - 1), 2)


def focus_report(ratios):
    for tool in runtime.TOOLCHAINS:

        def score(a, b):
            return ratios["half", tool, matrix.FOCUS, a, b]

        worst = {}
        for mode in ("c", *matrix.VARIANTS):
            direct = [score(mode + "0", f"{mode}{j}") for j in GAPS]
            span, stable = matrix.effect(direct)
            print(
                tool,
                mode,
                "vs zero",
                [pct(x[0]) for x in direct],
                "spread pp",
                round(100 * span, 2),
                "stable",
                stable,
            )
            if mode == "c":
                continue
            table = [[score(f"c{i}", f"{mode}{j}")[0] for i in GAPS] for j in GAPS]
            worst[mode] = max(map(max, table))
            print("rows Nova columns C", [[pct(x) for x in row] for row in table])
            if mode != "current":
                print(
                    "vs current",
                    [pct(score(f"current{j}", f"{mode}{j}")[0]) for j in GAPS],
                )
                print(
                    "worst improvement pp",
                    round(100 * (worst["current"] - worst[mode]), 2),
                )


def report(groups, target):
    print("pairs", sum(map(len, groups.values())))
    ratios = {k: runtime.ratios(rows) for k, rows in groups.items()}
    for key, scores in ratios.items():
        if key[3] == key[4] and abs(scores[0] - 1) > 0.05:
            print("noise", key, pct(scores[0]))
    peak = max(b for rows in groups.values() for _, _, _, _, b in rows)
    print("peak KiB", peak)
    if target == "focus":
        return focus_report(ratios)
    all_c = {}
    for j in GAPS:
        data = {m: {} for m in CONTROLS}
        for (case, tool, order, a, b), scores in ratios.items():
            if b != f"{target}{j}" or a == target + "0":
                continue
            key = case, tool, order
            mode = a.rstrip("0123456789")
            assert mode == "c" or a == f"{mode}{j}"
            if mode == "c":
                all_c.setdefault(key, []).append(scores[0])
            data[mode][key] = max(data[mode].get(key, 0), scores[0])
        for mode, vals in data.items():
            print(
                j,
                mode,
                runtime.band(vals.values()),
                pct(median(vals.values())),
                sum(v <= 1.10 for v in vals.values()),
            )
        print("gate", j, *matrix.gate(data, peak))
    assert len(all_c) == 54 and all(len(v) == 16 for v in all_c.values())
    print("all C within110", sum(max(v) <= 1.10 for v in all_c.values()))
    print("base median% within110-all worst% over125 all-splits-over125")
    for mode in CONTROLS:
        by_input = {}
        selected = {}
        for key, scores in ratios.items():
            if key[3].rstrip("0123456789") == mode:
                selected[key] = scores
                by_input.setdefault(key[:3], []).append(scores[0])
        assert len(by_input) == 54
        assert all(len(v) == (16 if mode == "c" else 4) for v in by_input.values())
        worst = max(selected, key=lambda k: selected[k][0])
        print(
            mode,
            pct(median(x[0] for x in selected.values())),
            sum(max(v) <= 1.10 for v in by_input.values()),
            pct(selected[worst][0]),
            sum(v[0] > 1.25 for v in selected.values()),
            sum(min(v) > 1.25 for v in selected.values()),
            *worst,
        )


if __name__ == "__main__":
    version = int(os.getenv("LEVEL_VERSION", "19"))
    target = os.environ["VARIANT"]
    if version not in (17, 19) or target not in ("focus", *unroll.CANDIDATES):
        raise ValueError("specify VARIANT and LEVEL_VERSION")
    with levels.profiles(Profile) as p:
        study = make(target, version, p)
        runtime.cli(
            study,
            runtime.HERE / f"unroll_{target}{version}",
            partial(report, target=target),
        )
