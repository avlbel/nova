"""Recheck the D110 grid with default<O2>, holding every previous ELF as a control."""

import os
from statistics import median, quantiles

import wide_time as wt
from isolate_probe import hot, isolate, section
from wide_time import ct, levels, lt, pct, probe, runtime, vt, wc


class Profile(wt.Profile):
    MODES = (*wt.Profile.MODES, *("old" + m for m in wc.MODULES))

    def lower(self, text, mode):
        if mode in wc.MODULES:
            self.mode = "llvm"
            code, selected = isolate.lower(text, 19, "local")
            assert selected == ("work",)
            return code
        return super().lower(text, mode.removeprefix("old"))


def pairs(neighbors):
    yield from wc.pairs(neighbors)
    for base, gap, _ in wc.positions(neighbors):
        target = f"{base}{gap}"
        yield "old" + target, target


def refs():
    return {
        r["module"]: r
        for r in runtime.read(runtime.HERE / "isolate19.csv")
        if r["mode"] == "local"
        and r["symbol"] == "fn_work"
        and r["module"] in wc.MODULES
    }


class Study(vt.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    for gap in wc.variants(base.removeprefix("old"), self.neighbors):
                        yield (name, tool, f"{base}{gap}"), kernel

    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, rows = super().prepare(tmp, sanitize, inspect)
        if sanitize:
            return paths, rows
        seen = {}
        for r in rows:
            mode = r["base"]
            r.update(loop=0, hot="-")
            if mode.removeprefix("old") not in wc.MODULES:
                continue
            key = r["case"], r["tool"], r["mode"]
            app = paths[key]
            if app not in seen:
                obj = tmp / (r["tool"] + "_" + mode) / "work.o"
                start, n = probe.symbols(obj)["fn_work"]
                data = section(obj, ".text")
                offset, _, region = hot(data[start : start + n])
                addr = r["entry"] + offset
                origin = probe.section(app)[0]
                assert (
                    addr % 64 == 0
                    and section(app, ".text")[
                        addr - origin : addr - origin + len(region)
                    ]
                    == region
                )
                seen[app] = addr, runtime.digest(region)
            r["loop"], r["hot"] = seen[app]
        self.reference(self.kind, self.version, rows)
        return paths, rows

    def reference(self, kind, version, rows):
        assert kind == wt.KIND and version == 19
        prior = {
            (r["case"], r["tool"], r["mode"]): r
            for r in runtime.read(self.previous / "builds.csv")
        }
        current = refs()
        for r in rows:
            base = r["base"]
            gap = int(r["gap"])
            assert r["mode"] == base + str(gap)
            old = prior[r["case"], r["tool"], r["mode"].removeprefix("old")]
            for k in ("source", "payload", "entry", "main", "driver_obj", "actual"):
                assert str(r[k]) == old[k], (base, k)
            if base not in wc.MODULES:
                assert all(
                    str(r[k]) == v
                    for k, v in old.items()
                    if k in r and k not in ("ns", "mode", "base")
                )
            else:
                ref = current[base]
                assert r["obj"] == ref["obj"]
                if not gap:
                    assert r["binary"] == ref["binary"]
                if "hot" in r:
                    assert r["hot"] == ref["hot"] and r["hot"] != old["hot"]
                    assert int(r["loop"]) == int(ref["loop"]) + gap == int(old["loop"])

    def replay(self, root):
        groups = super().replay(root)
        assert runtime.read(root / "inputs.csv") == runtime.read(
            self.previous / "inputs.csv"
        )
        return groups


def make(p, neighbors):
    modes = (
        *wc.CONTROLS,
        *(wc.MODULES if neighbors else ("solo",)),
        *dict.fromkeys("old" + base for base, _, _ in wc.positions(neighbors)),
    )
    create = lt.program(p)

    def factory(text, mode):
        return create(probe.MODULES.get(mode.removeprefix("old"), text), mode)

    cases = {
        name: vt.workload(
            wt.KIND, density, factory, modes=modes, comparisons=lambda: pairs(neighbors)
        )
        for name, density in ct.TASKS.items()
    }
    study = Study(cases, 201467 + neighbors, 32, wt.vc.driver(wt.KIND))
    study.kind, study.version, study.neighbors = wt.KIND, 19, neighbors
    study.previous = runtime.HERE / ("wide_neighbors19" if neighbors else "wide_solo19")
    return study


def report(groups, neighbors):
    print("total", sum(map(len, groups.values())))
    selected = {k: v for k, v in groups.items() if not k[3].startswith("old")}
    wt.report(selected, neighbors)
    for base, gap, _ in wc.positions(neighbors):
        target = f"{base}{gap}"
        scores = {
            k: runtime.ratios(rows)
            for k, rows in groups.items()
            if k[3] == "old" + target
        }
        assert len(scores) == 54
        mid = median(v[0] for v in scores.values())
        k = max(scores, key=lambda key: scores[key][0])
        maximum = scores[k][0]
        qs = quantiles([y / x for x, y, *_ in groups[k]], method="inclusive")
        print(
            "D110",
            target,
            pct(mid),
            pct(maximum),
            mid <= 1.05 and maximum <= 1.25,
            *k[:3],
            list(map(pct, qs)),
            list(map(pct, scores[k][1:])),
        )


if __name__ == "__main__":
    variant = os.getenv("WIDE", "solo")
    if variant not in ("solo", "neighbors"):
        raise ValueError("use WIDE=solo or WIDE=neighbors")
    neighbors = variant == "neighbors"
    with levels.profiles(Profile) as p:
        runtime.cli(
            make(p, neighbors),
            runtime.HERE / f"local_{variant}19",
            lambda groups: report(groups, neighbors),
        )
