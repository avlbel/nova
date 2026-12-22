"""Exercise end placements on two additional record comparisons."""

from functools import partial
import os

from wide_time import Profile, ct, levels, lt, probe, report, runtime, vt, wc
from isolate_probe import section, isolate
from versus_c.llvm01 import adjacent_fields as app

POSITIONS = wc.positions(False)[::3]
PAIRS = tuple((a, b) for a, b in wc.pairs(False) if b in ("solo0", "solo192"))


class Solo(Profile):
    def lower(self, text, mode):
        if mode == "solo":
            code, chosen = isolate.lower(text, 19, "solo")
            assert chosen == ("work",)
            assert super().lower(text, mode) == code
            return code
        return super().lower(text, mode)


class Study(vt.Study):
    kinds = app.KINDS
    model = staticmethod(app.model)

    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    gaps = (
                        wc.GAPS if base == "c" else (0, 192 if base == "solo" else 48)
                    )
                    for gap in gaps:
                        yield (name, tool, f"{base}{gap}"), kernel

    def validate(self, exe, kernel):
        for rows in app.boundaries():
            assert self.invoke(exe, rows, 3)[0] == self.model(self.kind, rows)
        for case in self.cases.values():
            for rows, out, _ in case.samples.values():
                assert self.invoke(exe, rows, 2)[0] == out

    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, rows = super().prepare(tmp, sanitize, inspect)
        seen = {}
        for r in rows:
            r.update(loop=0, hot="-")
            if r["base"] != "solo":
                continue
            exe = paths[r["case"], r["tool"], r["mode"]]
            if exe not in seen:
                obj = tmp / (r["tool"] + "_solo") / "work.o"
                start, n = probe.symbols(obj)["fn_work"]
                body = section(obj, ".text")[start : start + n]
                offset, hot = region(body)
                addr = r["entry"] + offset
                rel = addr - probe.section(exe)[0]
                assert (
                    addr % 64 == 0
                    and section(exe, ".text")[rel : rel + len(hot)] == hot
                )
                seen[exe] = addr, runtime.digest(hot)
            r["loop"], r["hot"] = seen[exe]
        if rows:
            self.reference(self.kind, self.version, rows)
        return paths, rows

    def reference(self, kind, version, rows):
        assert kind in self.kinds and version == 19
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
                assert int(r["actual"]) == int(r["gap"])
                if "loop" in r:
                    addr = int(r["loop"])
                    assert addr % 64 == 0 and 0 < addr - int(r["entry"]) < 1024
                    assert len(r["hot"]) == 64 and r["hot"] == old["hot"]
            elif mode == "c":
                gap = int(r["gap"])
                assert int(r["actual"]) == (
                    gap // 32 * 32 if r["tool"] == "gcc" else gap
                )


def region(body):
    # Unique backward short jump to the unrolled loop increment.
    candidates = []
    for end in range(2, len(body) + 1):
        if body[end - 2] == 0xEB and 128 <= body[end - 1] < 192:
            offset = end + body[end - 1] - 256
            if (
                offset >= 0
                and offset % 64 == 0
                and body[offset : offset + 4] == bytes.fromhex("49 83 c0 04")
            ):
                candidates.append((offset, body[offset:end]))
    assert len(candidates) == 1, body.hex()
    return candidates[0]


def make(p, kind):
    factory = lt.program(p)
    kernels = {m: factory(app.source(kind, m), m) for m in (*wc.CONTROLS, "solo")}
    assert len(PAIRS) == 32
    cases = {}
    for name, density in ct.TASKS.items():
        samples = {}
        for n, reps in zip(ct.rk.SIZES, (65536, 512, 16), strict=True):
            for order, rows, out in app.inputs(kind, n, density):
                samples[f"{n}-{order}"] = rows, out, reps
        cases[name] = ct.rk.Case(kernels, samples, PAIRS, None)
    study = Study(cases, 201473 + app.KINDS.index(kind), 32, app.driver(kind))
    study.kind, study.version = kind, 19
    return study


if __name__ == "__main__":
    kind = os.environ.get("FIELDS", "rollback")
    with levels.profiles(Solo) as p:
        runtime.cli(
            make(p, kind),
            runtime.HERE / f"fields_{kind}19",
            partial(report, neighbors=False, positions=POSITIONS),
        )
