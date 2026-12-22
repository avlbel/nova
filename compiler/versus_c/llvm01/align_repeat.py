"""Confirm phase-zero losses at the two aligned addresses on the original ELF files."""

from dataclasses import replace
from statistics import quantiles

import align_time as at

SAME_ENTRY = ("quad32", "aligned0")
SAME_MAIN = ("aligned0", "aligned32")
TARGETS = (("c48", "aligned32"), ("quad32", "aligned32"), SAME_ENTRY, SAME_MAIN)
PAIRS = (*TARGETS, *((m, m) for m in ("c48", "quad32", "aligned0", "aligned32")))


class Repeat(at.Study):
    def reference(self, kind, version, builds):
        super().reference(kind, version, builds)
        base = at.runtime.HERE / "align_time19"
        old = {(r["tool"], r["mode"]): r for r in at.runtime.read(base / "builds.csv")}
        for r in builds:
            ref = old[r["tool"], r["mode"]]
            assert all(str(r[k]) == v for k, v in ref.items() if k != "ns")
        for tool in at.runtime.TOOLCHAINS:
            x, y, z = (old[tool, m] for m in ("quad32", "aligned0", "aligned32"))
            assert x["entry"] == y["entry"] and x["assembly"] == y["assembly"]
            assert x["main"] != y["main"] == z["main"]
            assert int(z["entry"]) - int(y["entry"]) == 32
        assert [
            r
            for r in at.runtime.read(base / "inputs.csv")
            if r["order"].endswith("-phase0")
        ] == [{k: str(v) for k, v in row.items()} for row in self.inputs()]


def make(p):
    original = at.make(p).cases["low"]
    case = replace(
        original,
        kernels={m: original.kernels[m] for m in ("c", "quad", "aligned")},
        samples={k: v for k, v in original.samples.items() if k.endswith("-phase0")},
        pairs=PAIRS,
    )
    study = Repeat({"low": case}, 201443, 128, at.vc.driver(at.KIND))
    study.kind, study.version = at.KIND, 19
    return study


def report(groups):
    assert len(groups) == 32 and all(len(g) == 128 for g in groups.values())
    print("pairs", sum(map(len, groups.values())))
    ok = True
    for key, rows in sorted(groups.items()):
        scores = at.runtime.ratios(rows)
        if key[3:] == SAME_ENTRY:
            ok &= abs(scores[0] - 1) <= 0.05
        elif key[3:] == SAME_MAIN:
            ok &= scores[0] >= 1.10 and min(scores) > 1
        if key[3] == key[4] and abs(scores[0] - 1) > 0.05:
            print("noise", key, at.pct(scores[0]))
        if key[3:] == TARGETS[0] and scores[0] > 1.25:
            print("outside C threshold", key)
        q1, _, q3 = quantiles([b / a for a, b, *_ in rows], method="inclusive")
        print(*key[1:], list(map(at.pct, scores)), at.pct(q1), at.pct(q3))
    print("placement evidence", ok)


if __name__ == "__main__":
    with at.levels.profiles(at.Profile) as p:
        at.runtime.cli(make(p), at.runtime.HERE / "align_repeat19", report)
