"""One placement on the signed rise transfer case, with independent C placements."""

from functools import partial

from wide_time import (
    Profile,
    ct,
    levels,
    linked,
    loop_bytes,
    lt,
    probes,
    report,
    runtime,
    vc,
    vt,
    wc,
)
from versus_c.llvm01 import rise_cases as rise


class Study(vt.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    for gap in wc.GAPS if base == "c" else (0,):
                        yield (name, tool, f"{base}{gap}"), kernel

    def validate(self, exe, kernel):
        for rows in vc.boundaries("adjacent"):
            assert self.invoke(exe, rows, 3)[0] == rise.model(rows)
        for case in self.cases.values():
            for rows, out, _ in case.samples.values():
                assert self.invoke(exe, rows, 2)[0] == out

    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, rows = super().prepare(tmp, sanitize, inspect)
        if sanitize:
            return paths, rows
        seen = {}
        for r in rows:
            r.update(loop=0, hot="-")
            if r["base"] != "solo":
                continue
            exe = paths[r["case"], r["tool"], r["mode"]]
            if exe not in seen:
                meta, _ = loop_bytes(tmp / (r["tool"] + "_solo"))
                assert meta["alignment"] >= 64
                seen[exe] = linked(exe, r["entry"], meta)
                assert seen[exe][1] == meta["hot"]
            r["loop"], r["hot"] = seen[exe]
            assert r["loop"] % 64 == 0
        return paths, rows

    def reference(self, kind, version, rows):
        assert (kind, version) == ("rise", 19)
        previous = probes()["solo"]
        first = {}
        for r in rows:
            mode = r["base"]
            assert r["mode"] == mode + str(r["gap"])
            old = first.setdefault((r["tool"], mode), r)
            assert all(
                old[k] == r[k]
                for k in ("source", "payload", "obj", "main", "driver_obj")
            )
            assert int(r["entry"]) - int(old["entry"]) == int(r["actual"])
            if mode == "solo":
                assert r["obj"] != previous["obj"]
                if "loop" in r:
                    addr = int(r["loop"])
                    assert addr % 64 == 0 and 0 < addr - int(r["entry"]) < 1024
                    assert len(r["hot"]) == 64 and r["hot"] != previous["hot"]
            elif mode == "c":
                gap = int(r["gap"])
                assert int(r["actual"]) == (
                    gap // 32 * 32 if r["tool"] == "gcc" else gap
                )


def make(p):
    factory = lt.program(p)
    kernels = {m: factory(rise.source(m), m) for m in (*wc.CONTROLS, "solo")}
    pairs = tuple((a, b) for a, b in wc.pairs(False) if b == "solo0")
    assert len(pairs) == 16
    cases = {}
    for name, density in ct.TASKS.items():
        samples = {}
        for n, reps in zip(ct.rk.SIZES, (65536, 512, 16), strict=True):
            for order, rows, out in rise.inputs(n, density):
                samples[f"{n}-{order}"] = rows, out, reps
        cases[name] = ct.rk.Case(kernels, samples, pairs, None)
    study = Study(cases, 201461, 32, rise.driver())
    study.kind, study.version = "rise", 19
    return study


if __name__ == "__main__":
    with levels.profiles(Profile) as p:
        runtime.cli(
            make(p),
            runtime.HERE / "wide_rise19",
            partial(report, neighbors=False, positions=(("solo", 0, 0),)),
        )
