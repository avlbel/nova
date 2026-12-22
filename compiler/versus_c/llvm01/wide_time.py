"""Exercise D107 loop alignment on the D104 inputs and archived controls."""

import os
from statistics import median, quantiles
import subprocess as sp

from loop_probe import loop_bytes, probe
from unroll_time import CONTROLS, KIND, ct, levels, lt, pct, runtime, vc, vt
from versus_c.llvm01 import loop_hint, wide_cases as wc


class Profile(loop_hint.Profile):
    MODES = ("llvm", "route", "joint", "current", "quad", *wc.MODULES)

    def lower(self, text, mode):
        return super().lower(text, "loop64" if mode in wc.MODULES else mode)


def probes():
    return {
        r["module"]: r
        for r in runtime.read(runtime.HERE / "loop_probe19.csv")
        if r["mode"] == "loop64"
    }


def linked(exe, entry, ref):
    base, size, _ = probe.section(exe)
    raw = exe.parent / "text.bin"
    sp.run(["objcopy", "--only-section=.text", "-O", "binary", exe, raw], check=True)
    data = raw.read_bytes()
    address = entry + int(ref["loop_offset"])
    offset = address - base
    assert len(data) == size and 0 <= offset <= size - 118
    return address, runtime.digest(data[offset : offset + 118])


class Study(vt.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    for gap in wc.variants(base, self.neighbors):
                        yield (name, tool, f"{base}{gap}"), kernel

    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, rows = super().prepare(tmp, sanitize, inspect)
        if sanitize:
            return paths, rows
        refs = probes()
        seen = {}
        for r in rows:
            mode = r["base"]
            r.update(loop=0, hot="-")
            if mode not in wc.MODULES:
                continue
            key = r["case"], r["tool"], r["mode"]
            exe = paths[key]
            if exe not in seen:
                meta, _ = loop_bytes(tmp / (r["tool"] + "_" + mode))
                assert all(str(v) == refs[mode][k] for k, v in meta.items())
                seen[exe] = linked(exe, r["entry"], meta)
            r["loop"], r["hot"] = seen[exe]
            wc.check_placement(r, refs[mode])
        return paths, rows

    def reference(self, kind, version, rows):
        assert kind == KIND and version == 19
        prior = {
            (r["case"], r["tool"], r["mode"]): r
            for r in runtime.read(runtime.HERE / "unroll_quad19/builds.csv")
        }
        refs = probes()
        keys = set()
        for row in rows:
            base, gap, tool = row["base"], int(row["gap"]), row["tool"]
            key = row["case"], tool, row["mode"]
            assert key not in keys and row["mode"] == f"{base}{gap}"
            keys.add(key)
            if base not in wc.MODULES:
                assert all(str(row[k]) == v for k, v in prior[key].items() if k != "ns")
                continue
            ref = refs[base]
            assert all(row[k] == ref[k] for k in ("source", "payload", "obj"))
            assert row["driver_obj"] == prior[row["case"], tool, "quad0"]["driver_obj"]
            if gap == 0:
                assert row["binary"] == ref["binary"]
            if "loop" in row:
                wc.check_placement(row, ref)
        assert keys == {key for key, _ in self.programs()}

    def replay(self, root):
        groups = super().replay(root)
        assert runtime.read(root / "inputs.csv") == runtime.read(
            runtime.HERE / "unroll_quad19/inputs.csv"
        )
        for row in runtime.read(root / "builds.csv"):
            if row["base"] in wc.MODULES:
                wc.check_placement(row, probes()[row["base"]])
        return groups


def make(p, neighbors):
    assert wc.CONTROLS == (*CONTROLS, "quad")
    modes = (*wc.CONTROLS, *(wc.MODULES if neighbors else ("solo",)))
    create = lt.program(p)

    def factory(text, mode):
        return create(probe.MODULES.get(mode, text), mode)

    cases = {
        name: vt.workload(
            KIND, density, factory, modes=modes, comparisons=lambda: wc.pairs(neighbors)
        )
        for name, density in ct.TASKS.items()
    }
    study = Study(cases, 201453 + neighbors, 32, vc.driver(KIND))
    study.kind, study.version, study.neighbors = KIND, 19, neighbors
    return study


def report(groups, neighbors, *, positions=None):
    ratios = {k: runtime.ratios(rows) for k, rows in groups.items()}
    peak = max(b for rows in groups.values() for _, _, _, _, b in rows)
    checks = [r[0] for k, r in ratios.items() if k[3] == k[4]]
    print("pairs", sum(map(len, groups.values())), "peak KiB", peak)
    print("noise", sum(not 0.95 <= v <= 1.05 for v in checks), "/", len(checks))
    for base, gap, peer in positions or wc.positions(neighbors):
        target = f"{base}{gap}"
        data = {m: {} for m in wc.CONTROLS}
        direct = {}
        for (case, tool, order, a, b), scores in ratios.items():
            if b != target:
                continue
            key = case, tool, order
            if a == "solo0":
                direct[key] = scores
            elif a != b:
                mode = a.rstrip("0123456789")
                assert mode == "c" or a == f"{mode}{peer}"
                data[mode][key] = max(data[mode].get(key, 0), scores[0])
        print("gate", target, *wc.gate(data, peak))
        print("to solo0", target, *wc.compare(direct))
    for mode in wc.CONTROLS:
        cells = {k: r for k, r in ratios.items() if k[3].rstrip("0123456789") == mode}
        worst = max(cells, key=lambda k: cells[k][0])
        per_input = {}
        for k, r in cells.items():
            per_input[k[:3]] = max(per_input.get(k[:3], 0), r[0])
        assert len(per_input) == 54
        qs = quantiles([b / a for a, b, *_ in groups[worst]], method="inclusive")
        print(
            mode,
            "median",
            pct(median(r[0] for r in cells.values())),
            "within110",
            sum(x <= 1.1 for x in per_input.values()),
            "worst",
            *worst,
            list(map(pct, cells[worst])),
            list(map(pct, qs)),
            "over125",
            sum(r[0] > 1.25 for r in cells.values()),
            "all splits",
            sum(min(r) > 1.25 for r in cells.values()),
        )


if __name__ == "__main__":
    variant = os.getenv("WIDE", "solo")
    if variant not in ("solo", "neighbors"):
        raise ValueError("use WIDE=solo or WIDE=neighbors")
    neighbors = variant == "neighbors"
    with levels.profiles(Profile) as p:
        runtime.cli(
            make(p, neighbors),
            runtime.HERE / f"wide_{variant}19",
            lambda groups: report(groups, neighbors),
        )
