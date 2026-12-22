"""Cross the external selection predicates with four linked placements."""

from functools import partial
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
from time import perf_counter_ns

import place_time as pt
from place_time import ct, lt, levels, runtime, short, GAPS
from versus_c.llvm01 import varied_cases as vc

MODES = (*ct.MODES, "route")


def pairs():
    for g in GAPS:
        r = f"route{g}"
        for m in ct.MODES:
            yield f"{m}{g}", r
        yield "route0", r
        yield f"c{g}", f"c{g}"


def workload(kind, density, factory, *, modes=MODES, comparisons=pairs):
    kernels = {m: factory(vc.source(kind, m), m) for m in modes}
    samples = {}
    for n, reps in zip(ct.rk.SIZES, (65536, 512, 16), strict=True):
        for label, x in vc.inputs(kind, n, density):
            y = vc.model(kind, x)
            assert y[0] == (n - (kind == "adjacent")) * density // 8
            samples[f"{n}-{label}"] = x, y, reps
    return ct.rk.Case(kernels, samples, tuple(comparisons()), partial(verify, kind))


def verify(kind, exe, kernel):
    for x in vc.boundaries(kind):
        assert ct.invoke(exe, x, 3)[0] == vc.model(kind, x)


def reference(kind, version, rows):
    baseline = {
        r["mode"]: r
        for r in runtime.read(runtime.HERE / f"short{version}/builds.csv")
        if r["module"] == kind
    }
    assert baseline["word"]["obj"] == baseline["route"]["obj"]
    assert baseline["word"]["ir"] == baseline["route"]["ir"]
    positions = {}
    for r in rows:
        mode, gap = r["base"], int(r["gap"])
        assert r["mode"] == mode + str(gap) and gap in GAPS
        key = r["tool"], mode
        status = (r["obj"], r["driver_obj"], int(r["main"]))
        assert positions.setdefault(key, status) == status
        if mode in ("llvm", "route"):
            assert r["obj"] == baseline[mode]["obj"]
            assert r["payload"] == baseline[mode]["ir"]
        offset = int(r["entry"]) - positions.setdefault((*key, 0), int(r["entry"]))
        if mode in ("route", "llvm"):
            assert offset == gap
        assert int(r["actual"]) == offset
    assert len(positions) == len(runtime.TOOLCHAINS) * len(MODES) * 2


class Study(ct.Study):
    reference = staticmethod(reference)

    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for mode, kernel in case.kernels.items():
                    for gap in GAPS:
                        yield (name, tool, mode + str(gap)), kernel

    def metadata(self, cpu):
        env = super().metadata(cpu)
        env.update(kind=self.kind, version=self.version)
        return env

    def validate(self, exe, kernel):
        verify(self.kind, exe, kernel)
        for case in self.cases.values():
            for xs, ys, _ in case.samples.values():
                assert self.invoke(exe, xs, 2)[0] == ys

    def with_sanitizers(self, tmp):
        driver = tmp / "host.c"
        driver.write_bytes(self.driver_bytes)
        for mode, kernel in next(iter(self.cases.values())).kernels.items():
            if mode == "rust":
                continue
            if kernel.backend == "llvm":
                src = tmp / "probe.ll"
                ir = kernel.generate()
                assert ir.count(") {\n") == 1
                src.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
                exe = tmp / "probe"
                sp.run(
                    [
                        "clang",
                        "-O2",
                        *ct.cc_flags("clang", True),
                        driver,
                        src,
                        "-o",
                        exe,
                    ],
                    check=True,
                )
                symbols = sp.check_output(
                    ["objdump", "-d", "--disassemble=fn_work", exe], text=True
                )
                assert (
                    "__asan_report_load" in symbols and "__asan_report_store" in symbols
                )
                self.validate(exe, kernel)
                print("IR ASan", self.kind, mode, flush=True)
                continue
            for tool in runtime.TOOLCHAINS:
                folder = tmp / (tool + "_" + mode)
                runtime.build(folder, tool, kernel, True, self.driver_bytes)
                imports = sp.check_output(["nm", "-u", folder / "work.o"], text=True)
                assert "__asan_" in imports and "__ubsan_" in imports, (
                    tool,
                    mode,
                    imports,
                )
                self.validate(folder / "app", kernel)
                print("ASan UBSan", self.kind, tool, mode, flush=True)
        return {}, []

    def prepare(self, tmp, sanitize=False, inspect=False):
        lt.lc.sc.select(
            self.version,
            Path(os.environ["NOVA_LLVM_LIB"])
            if "NOVA_LLVM_LIB" in os.environ
            else None,
        )
        if sanitize:
            return self.with_sanitizers(tmp)
        paths, rows, ready, base, first = {}, {}, {}, {}, {}
        for key, kernel in self.programs():
            name, tool, label = key
            mode = kernel.mode
            gap = int(label[len(mode) :])
            folder = tmp / (tool + "_" + mode)
            if (tool, label) not in ready:
                if not gap:
                    base[tool, mode] = runtime.build(
                        folder, tool, kernel, False, self.driver_bytes
                    )
                original = base[tool, mode]
                start = perf_counter_ns()
                exe = pt.shift(folder, mode, gap)
                ns = perf_counter_ns() - start if gap else original["ns"]
                assert (
                    runtime.digest((folder / "work.o").read_bytes()) == original["obj"]
                )
                main, entry = pt.position(exe, original["symbol"])
                actual = entry - first.setdefault((tool, mode), entry)
                body = runtime.disassembly(exe, original["symbol"])
                assert "<" + original["symbol"] + ">" in runtime.disassembly(
                    exe, "main"
                )
                report = dict(
                    original,
                    mode=label,
                    base=mode,
                    gap=gap,
                    main=main,
                    entry=entry,
                    actual=actual,
                    driver_obj=runtime.digest((folder / "driver.o").read_bytes()),
                    binary=runtime.digest(exe.read_bytes()),
                    assembly=runtime.digest(body.encode()),
                    size=exe.stat().st_size,
                    ns=ns,
                )
                self.validate(exe, kernel)
                ready[tool, label] = exe, report
                if inspect:
                    print(tool, label, main, entry, body, flush=True)
            exe, report = ready[tool, label]
            paths[key] = exe
            rows[key] = dict(case=name, **report)
        builds = list(rows.values())
        self.reference(self.kind, self.version, builds)
        print(
            "checked",
            self.kind,
            self.version,
            len(ready),
            "builds",
            len(builds),
            "tasks",
            flush=True,
        )
        return paths, builds

    def replay(self, root):
        groups = super().replay(root)
        self.reference(self.kind, self.version, runtime.read(root / "builds.csv"))
        env = json.loads((root / "env.json").read_text())
        assert (env["kind"], env["version"], env["cpu"]) == (self.kind, self.version, 0)
        ref = json.loads((runtime.HERE / f"short{self.version}/env.json").read_text())
        assert env["llvm"] == ref["library"]
        return groups


def summary(groups, target="route", controls=ct.MODES):
    print("pairs", sum(map(len, groups.values())))
    ratios = {}
    for k, g in groups.items():
        scores = runtime.ratios(g)
        ratios.setdefault(k[3:], {})[k[:3]] = scores
        if k[3] == k[4] and abs(scores[0] - 1) > 0.05:
            print("noise", k, round((scores[0] - 1) * 100, 2))
    peak = max(x[4] for k, g in groups.items() if k[4].startswith(target) for x in g)
    print("peak KiB", peak)
    print("gap base min..max median% within110 all-splits-faster")
    all_ok = []
    for gap in GAPS:
        r = f"{target}{gap}"
        by = {}
        for m in (*controls, target):
            a = f"{m}{gap if m != target else 0}"
            rows = ratios[a, r]
            values = [x[0] for x in rows.values()]
            assert len(values) == 54
            by[m] = {k: v[0] for k, v in rows.items()}
            print(
                gap,
                m,
                runtime.band(values),
                round((median(values) - 1) * 100, 3),
                sum(v <= 1.10 for v in values),
                sum(max(x) < 1 for x in rows.values()),
            )
        passed = 0
        for task in ct.TASKS:
            for tool in runtime.TOOLCHAINS:
                for n in ct.rk.SIZES:
                    worst = max(
                        by[m][task, tool, f"{n}-{label}"]
                        for label in ct.ORDERS
                        for m in ("c", "gcc", "clang")
                    )
                    passed += int(worst <= 1.1 and peak <= 32768)
        fast = sum(v <= 0.90 for v in by["llvm"].values())
        ok = (
            passed >= 15
            and fast >= 45
            and max(by["llvm"].values()) <= 1.05
            and max(by["c"].values()) <= 1.25
        )
        if "route" in by:
            values = list(by["route"].values())
            ok = ok and median(values) <= 1.05 and max(values) <= 1.25
        if "joint" in by:
            values = list(by["joint"].values())
            ok = ok and median(values) <= 1.0 and max(values) <= 1.25
        all_ok.append(ok)
        print("gate", gap, passed, fast, ok)
    for m in controls:
        rows = [ratios[f"{m}{g}", f"{target}{g}"] for g in GAPS]
        columns = [[a[k][0] for a in rows] for k in rows[0]]
        print(
            "all",
            m,
            "within110",
            sum(max(c) <= 1.10 for c in columns),
            "over5-both",
            sum(min(c) < 0.95 and max(c) > 1.05 for c in columns),
        )
    print("accepted", all(all_ok))


def make(kind, version, p):
    study = Study(
        {
            task: workload(kind, density, lt.program(p))
            for task, density in ct.TASKS.items()
        },
        201415 + vc.KINDS.index(kind) + (3 if version == 17 else 0),
        48,
        vc.driver(kind),
    )
    study.kind, study.version = kind, version
    return study


if __name__ == "__main__":
    version = int(os.getenv("LEVEL_VERSION", "19"))
    kind = os.environ["PREDICATE"]
    if version not in (17, 19) or kind not in vc.KINDS:
        raise ValueError("specify PREDICATE and LEVEL_VERSION")
    with levels.profiles(short.Short) as p:
        study = make(kind, version, p)
        runtime.cli(study, runtime.HERE / f"varied_{kind}{version}", summary)
