"""Direct comparisons on the exact D94 inputs for one build profile."""

import json
import os
from statistics import median

import level_cost as lc
import compact_time as ct
import runtime
from versus_c.llvm01 import levels

SEED = 201403
MODES = levels.Profiles.MODES


def program(p):
    class Kernel(ct.Kernel):
        @property
        def backend(self):
            return "llvm" if self.mode in p.MODES else self.mode

        def generate(self):
            if self.mode in p.MODES:
                return p.lower(self.text, self.mode)
            return super().generate()

    return Kernel


def reference(version, builds, root=None, *, prefix="levels"):
    old = runtime.HERE / "word_speed"
    stage = runtime.HERE / f"{prefix}{version}"
    refs = {
        (r["case"], r["tool"], r["mode"]): r["obj"]
        for r in runtime.read(old / "builds.csv")
    }
    obj = {
        r["mode"]: r["obj"]
        for r in runtime.read(stage / "builds.csv")
        if r["module"] == "compact"
    }
    for r in builds:
        mode = r["mode"]
        if mode in obj:
            assert r["obj"] == obj[mode]
        else:
            assert r["obj"] == refs[r["case"], r["tool"], mode]
    if root:
        assert (root / "inputs.csv").read_bytes() == (old / "inputs.csv").read_bytes()
        assert (
            json.loads((root / "env.json").read_text())["llvm"]
            == json.loads((stage / "env.json").read_text())["library"]
        )


class Study(ct.Study):
    prefix = "levels"

    def prepare(self, tmp, sanitize=False, inspect=False):
        lc.sc.select(
            self.version,
            lc.Path(os.environ["NOVA_LLVM_LIB"])
            if "NOVA_LLVM_LIB" in os.environ
            else None,
        )
        paths, builds = super().prepare(tmp, sanitize, inspect)
        if not sanitize:
            reference(self.version, builds, prefix=self.prefix)
        return paths, builds

    def replay(self, root):
        groups = super().replay(root)
        reference(
            self.version, runtime.read(root / "builds.csv"), root, prefix=self.prefix
        )
        return groups


def report(groups, candidates=lc.CANDIDATES):
    (mode,) = {k[4] for k in groups if k[4] in candidates}
    ct.read_time.report(
        groups, orders=ct.ORDERS, candidates=dict.fromkeys(ct.TASKS, (mode,))
    )
    by = {}
    for k, g in sorted(groups.items()):
        r = ct.read_time.ratios(g)
        if k[3] == k[4]:
            if abs(r[0] - 1) > 0.05:
                print("noise", k, round((r[0] - 1) * 100, 2))
            continue
        by.setdefault(k[3], {})[k[:3]] = r
    for m, rows in by.items():
        worst = max(rows, key=lambda k: rows[k][0])
        print(
            "control",
            m,
            "10% faster",
            sum(v[0] <= 0.9 for v in rows.values()),
            "all splits faster",
            sum(max(v) < 1 for v in rows.values()),
            "worst",
            worst,
            round((rows[worst][0] - 1) * 100, 2),
            "median",
            round((median(v[0] for v in rows.values()) - 1) * 100, 2),
        )
    print("both C", sum(max(by["c"][k][0], by["skip"][k][0]) <= 1.10 for k in by["c"]))
    print("peak KiB", max(r[4] for k, g in groups.items() if k[4] == mode for r in g))


if __name__ == "__main__":
    version = int(os.getenv("LEVEL_VERSION", "19"))
    choice = os.environ["LEVEL_MODE"]
    if version not in (17, 19) or choice not in lc.CANDIDATES:
        raise ValueError("use LEVEL_VERSION 17 or 19 and LEVEL_MODE from level_cost.py")
    modes = ct.MODES + ("word", choice)
    pairs = tuple((a, choice) for a in modes) + (("c", "c"),)
    with levels.profiles() as p:
        study = Study(
            {t: ct.workload(t, modes, pairs, program(p)) for t in ct.TASKS},
            SEED,
            32,
            ct.DRIVER,
        )
        study.version = version
        runtime.cli(study, runtime.HERE / f"{choice}_speed{version}", report)
