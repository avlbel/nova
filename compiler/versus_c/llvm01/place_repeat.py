"""Repeat only the entry/loop contrasts in a different random order."""

import place_time as pt
from place_time import ct, lt, levels, runtime, short


def subset():
    return tuple(
        (a, b)
        for a, b in pt.pairs()
        if a == b or (a.startswith("route") and b.startswith("o1"))
    )


class Repeat(pt.Placement):
    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, rows = super().prepare(tmp, sanitize, inspect)
        runtime.match(runtime.HERE / "place_speed", rows)
        return paths, rows

    def replay(self, root):
        groups = super().replay(root)
        runtime.match(runtime.HERE / "place_speed", runtime.read(root / "builds.csv"))
        return groups


if __name__ == "__main__":
    with levels.profiles(short.Short) as p:
        study = Repeat(
            {t: ct.workload(t, pt.MODES, subset(), lt.program(p)) for t in ct.TASKS},
            201414,
            32,
            ct.DRIVER,
        )
        runtime.cli(study, runtime.HERE / "place_repeat", pt.report)
