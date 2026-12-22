"""Cross two neighbor transformations with fixed linked placements."""

from functools import partial
import json
import os

import varied_time as vt
from varied_time import GAPS, ct, levels, lt, runtime, vc
from versus_c.llvm01 import neighbor


def controls(target):
    return (*vt.MODES, "joint") if target == "current" else vt.MODES


def comparisons(target):
    for gap in GAPS:
        r = f"{target}{gap}"
        for m in controls(target):
            yield f"{m}{gap}", r
        yield f"{target}0", r


class Study(vt.Study):
    def metadata(self, cpu):
        return dict(super().metadata(cpu), variant=self.variant)

    def reference(self, kind, version, builds):
        previous = runtime.HERE / f"varied_{kind}{version}"
        peers = [r for r in builds if r["base"] != self.variant]
        prefix = "neighbor"
        if self.variant == "current":
            previous = runtime.HERE / f"neighbor_joint{version}"
            prefix = "current"
        runtime.match(previous, peers)
        vt.reference(kind, version, [r for r in peers if r["base"] != "joint"])
        expected = next(
            row
            for row in runtime.read(runtime.HERE / f"{prefix}_cost{version}/builds.csv")
            if row["module"] == kind and row["mode"] == self.variant
        )
        new = [r for r in builds if r["base"] == self.variant]
        assert len(new) == len(ct.TASKS) * len(runtime.TOOLCHAINS) * len(GAPS)
        for r in new:
            assert r["mode"] == self.variant + str(r["gap"])
            assert int(r["actual"]) == int(r["gap"]) in GAPS
            assert r["obj"] == expected["obj"] and r["payload"] == expected["ir"]
            ref = next(
                x
                for x in peers
                if x["mode"] == "route" + str(r["gap"]) and x["tool"] == r["tool"]
            )
            assert all(
                str(r[k]) == str(ref[k])
                for k in ("driver_obj", "entry", "main", "source")
            )

    def replay(self, root):
        groups = super().replay(root)
        previous = runtime.HERE / f"varied_{self.kind}{self.version}"
        assert (root / "inputs.csv").read_bytes() == (
            previous / "inputs.csv"
        ).read_bytes()
        env = json.loads((root / "env.json").read_text())
        assert env["variant"] == self.variant
        return groups


def make(target, version, p):
    kind = "adjacent"
    extra = target == "current"
    seed = (
        (201429 + int(version == 17))
        if extra
        else (201422 + neighbor.CANDIDATES.index(target) + (3 if version == 17 else 0))
    )
    study = Study(
        {
            name: vt.workload(
                kind,
                density,
                lt.program(p),
                modes=(*controls(target), target),
                comparisons=partial(comparisons, target),
            )
            for name, density in ct.TASKS.items()
        },
        seed,
        40 if extra else 48,
        vc.driver(kind),
    )
    study.kind, study.version, study.variant = kind, version, target
    return study


if __name__ == "__main__":
    version = int(os.getenv("LEVEL_VERSION", "19"))
    target = os.environ["VARIANT"]
    if version not in (17, 19) or target not in (*neighbor.CANDIDATES, "current"):
        raise ValueError("specify VARIANT and LEVEL_VERSION")
    with levels.profiles(
        neighbor.Current if target == "current" else neighbor.Profile
    ) as p:
        study = make(target, version, p)
        runtime.cli(
            study,
            runtime.HERE / f"neighbor_{target}{version}",
            partial(vt.summary, target=target, controls=controls(target)),
        )
