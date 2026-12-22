"""Exercise adjacent rows at eight fixed addresses, with or without neighbors."""

from functools import partial
import os

import align_time as at
import grid_link as gl
from align_probe import MODULES, pt, sc
from align_time import ct, levels, lt, runtime, vc, vt, KIND
from versus_c.llvm01 import grid_cases as grid


class Study(vt.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    if base in grid.NAMES:
                        slots = grid.SLOTS
                    elif base == "c":
                        slots = grid.GAPS
                    else:
                        slots = ("",)
                    for i in slots:
                        yield (name, tool, f"{base}{i}"), kernel

    def reference(self, kind, version, rows):
        old = {
            r["module"]: r
            for r in sc.read(sc.HERE / f"align{version}.csv")
            if r["mode"] == "aligned"
        }
        peers = {
            (r["tool"], r["base"]): r
            for r in sc.read(sc.HERE / f"unroll_quad{version}/builds.csv")
            if r["case"] == "low" and r["gap"] == "0"
        }
        fixed, hot = {}, set()
        for row in rows:
            mode, tool, base = row["mode"], row["tool"], row["base"]
            if base in grid.NAMES:
                i = int(mode[len(base) :])
                ref = old[base]
                assert int(row["entry"]) == grid.address(i)
                assert int(row["gap"]) == grid.padding(i, int(ref["offset"]))
                assert row["code"] == ref["body"] and row["driver_obj"] == ref["driver"]
                assert all(row[k] == ref[k] for k in ("source", "payload", "obj"))
                hot.add(row["hot"])
                for symbol in ("first", "second", "last"):
                    start = int(ref[symbol])
                    expected = (
                        start - int(ref["entry"]) + grid.address(i) if start else 0
                    )
                    assert int(row[symbol]) == expected
            else:
                ref = peers[tool, base]
                assert all(
                    row[k] == ref[k] for k in ("source", "payload", "obj", "driver_obj")
                )
                if base != "c":
                    assert row["binary"] == ref["binary"]
                    continue
                gap = int(row["gap"])
                assert mode == f"c{gap}" and gap in grid.GAPS
                assert int(row["entry"]) == (
                    0x1860 + gap // 32 * 32 if tool == "gcc" else 0x1850 + gap
                )
            assert int(row["main"]) == gl.MAIN
            assert len(row["driver_code"]) == 64
            assert fixed.setdefault("driver", row["driver_code"]) == row["driver_code"]
            if base in grid.NAMES:
                assert fixed.setdefault(mode, row["binary"]) == row["binary"]
        assert len(hot) == 1
        if self.geometry:
            previous = {
                r["order"]: r for r in sc.read(sc.HERE / "align_time19/inputs.csv")
            }
            for r in list(self.inputs())[:2]:
                assert {k: str(v) for k, v in r.items()} == previous[r["order"]]

    def prepare(self, tmp, sanitize=False, inspect=False):
        sc.select(self.version)
        if sanitize:
            if self.geometry:
                raise ValueError("use GRID=peers for single-function ASan checks")
            return self.with_sanitizers(tmp)
        paths, rows, ready = {}, {}, {}
        for key, kernel in self.programs():
            name, tool, label = key
            base = label.rstrip("0123456789")
            folder = tmp / (tool + "_" + base)
            if (tool, base) not in ready:
                built = runtime.build(folder, tool, kernel, False, self.driver_bytes)
                pt.shift(folder, kernel.mode, 0)
                info = gl.describe(folder, base) if base in grid.NAMES else None
                ready[tool, base] = built, info
            built, info = ready[tool, base]
            if info or base == "c":
                exe, meta = gl.fixed(folder, base, int(label[len(base) :]), info)
            else:
                exe = folder / "app"
                main, entry = pt.position(exe, built["symbol"])
                meta = dict(
                    gap=0,
                    main=main,
                    entry=entry,
                    driver_code="-",
                    section=gl.probe.section(exe)[1],
                    code="-",
                    hot="-",
                    first=0,
                    second=0,
                    last=0,
                )
            body = runtime.disassembly(exe, built["symbol"])
            if inspect:
                print(tool, label, meta, body, flush=True)
            self.validate(exe, kernel)
            paths[key] = exe
            rows[key] = dict(
                case=name,
                **dict(
                    built,
                    mode=label,
                    size=exe.stat().st_size,
                    binary=sc.digest(exe.read_bytes()),
                    assembly=sc.digest(body.encode()),
                ),
                base=base,
                driver_obj=sc.digest((folder / "driver.o").read_bytes()),
                **meta,
            )
        builds = list(rows.values())
        self.reference(self.kind, self.version, builds)
        print(
            "checked",
            self.version,
            len(builds),
            "builds",
            len({r["binary"] for r in builds}),
            "distinct",
            flush=True,
        )
        return paths, builds


def make(profile, geometry, version):
    factory = lt.program(profile)
    kernels = {"solo": factory(MODULES["solo"], "aligned")}
    if geometry:
        kernels.update({n: factory(MODULES[n], "aligned") for n in grid.NAMES[1:]})
        pairs = tuple(grid.geometry())
        seed, rounds = 201444, 48
    else:
        kernels.update({m: factory(vc.source(KIND, m), m) for m in ("c", *grid.PEERS)})
        pairs = tuple(grid.external())
        seed, rounds = 201445, 32
    case = ct.rk.Case(kernels, grid.samples(geometry), pairs, partial(vt.verify, KIND))
    study = Study({"low": case}, seed, rounds, vc.driver(KIND))
    study.kind, study.version, study.geometry = KIND, version, geometry
    return study


if __name__ == "__main__":
    from grid_report import report

    mode = os.getenv("GRID", "geometry")
    version = int(os.getenv("LEVEL_VERSION", "19"))
    if mode not in ("geometry", "peers") or version not in (19, 17):
        raise ValueError((mode, version))
    with levels.profiles(at.Profile) as p:
        runtime.cli(
            make(p, mode == "geometry", version),
            sc.HERE / f"grid_{mode}{version}",
            report,
        )
