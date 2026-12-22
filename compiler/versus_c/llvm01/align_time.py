"""Rare transitions at two distinct aligned positions with the ordinary linker."""

from functools import partial
from statistics import median

from align_probe import cases
from unroll_time import GAPS, KIND, ct, levels, lt, pct, runtime, vc, vt
from versus_c.llvm01 import align_hint, align_limits

PEERS = ("cpp", "rust", "goose", "llvm", "current", "quad")
POSITIONS = (0, 32)


class Profile(align_hint.Profile):
    MODES = (*align_hint.Profile.MODES, "current")


def comparisons():
    for g in POSITIONS:
        b = f"aligned{g}"
        for j in GAPS:
            yield f"c{j}", b
        for m in PEERS:
            yield f"{m}{g}", b
        yield b, b
    for j in GAPS:
        yield f"c{j}", f"c{j}"


def samples():
    selected = {}
    for i, x in enumerate(list(cases())[8:]):
        n, phase = len(x), i % 8
        y = vc.model(KIND, x)
        assert y[1 : 1 + y[0]] == x[phase : n - 1 : 8] and y[1 + y[0] :] == x[y[0] :]
        selected[f"{n}-phase{phase}"] = x, y, {257: 8192, 4097: 512}[n]
    assert len(selected) == 16
    return selected


class Study(vt.Study):
    def reference(self, kind, version, builds):
        root = runtime.HERE
        peers = {
            (r["tool"], r["mode"]): r
            for r in runtime.read(root / "unroll_quad19/builds.csv")
            if r["case"] == "low"
        }
        placement = {
            r["gap"]: r
            for r in runtime.read(root / "align19.csv")
            if r["module"] == "solo"
            and r["layout"] == "normal"
            and r["mode"] == "aligned"
        }
        assert version == 19 and kind == KIND
        for r in builds:
            if r["base"] == "aligned":
                old = placement[str(r["gap"])]
                assert all(
                    str(r[k]) == old[k]
                    for k in ("main", "entry", "source", "payload", "binary", "obj")
                )
                assert str(r["driver_obj"]) == old["driver"]
                assert int(r["actual"]) == int(r["gap"]) // 32 * 32
            else:
                old = peers[r["tool"], r["mode"]]
                assert all(str(r[k]) == v for k, v in old.items() if k != "ns")


def make(p):
    factory = lt.program(p)
    pairs = tuple(comparisons())
    assert len(pairs) == len(set(pairs)) == 26
    case = ct.rk.Case(
        {m: factory(vc.source(KIND, m), m) for m in ("c", *PEERS, "aligned")},
        samples(),
        pairs,
        partial(vt.verify, KIND),
    )
    study = Study({"low": case}, 201442, 32, vc.driver(KIND))
    study.kind, study.version = KIND, 19
    return study


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    ratios = {k: runtime.ratios(rows) for k, rows in groups.items()}
    for key, values in ratios.items():
        if key[3] == key[4] and abs(values[0] - 1) > 0.05:
            print("noise", key, pct(values[0]))
    print(
        "peak KiB", max(max(a, b) for rows in groups.values() for _, _, _, a, b in rows)
    )
    for g in POSITIONS:
        failures = []
        for mode in ("c", *PEERS):
            rows = {
                k: v
                for k, v in ratios.items()
                if k[4] == f"aligned{g}"
                and k[3] in ({f"c{j}" for j in GAPS} if mode == "c" else {f"{mode}{g}"})
            }
            assert len(rows) == (128 if mode == "c" else 32)
            failures.extend(
                (mode, reason)
                for reason in align_limits.violations(
                    mode, [v[0] for v in rows.values()]
                )
            )
            worst = max(rows, key=lambda k: rows[k][0])
            print(
                g,
                mode,
                "median",
                pct(median(v[0] for v in rows.values())),
                "worst",
                worst[1:4],
                list(map(pct, rows[worst])),
            )
            if mode == "c":
                print(
                    "all C within 110",
                    sum(
                        max(rows["low", t, o, f"c{j}", f"aligned{g}"][0] for j in GAPS)
                        <= 1.10
                        for t in runtime.TOOLCHAINS
                        for o in samples()
                    ),
                    "/32",
                )
        print(g, "violations", failures)


if __name__ == "__main__":
    with levels.profiles(Profile) as p:
        runtime.cli(make(p), runtime.HERE / "align_time19", report)
