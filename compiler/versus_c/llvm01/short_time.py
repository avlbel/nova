"""Execution against D94 peers for the independently selected short pipeline."""

from functools import partial
import os

import level_time as lt
from level_time import ct, levels, runtime
from versus_c.llvm01 import short_passes as short


def main():
    version = int(os.getenv("LEVEL_VERSION", "19"))
    choice = os.environ["LEVEL_MODE"]
    if version not in (17, 19) or choice not in short.CANDIDATES:
        raise ValueError("use LEVEL_VERSION 17 or 19 and LEVEL_MODE from short_cost.py")
    modes = ct.MODES + ("word", choice)
    pairs = tuple((a, choice) for a in modes) + (("c", "c"),)
    with levels.profiles(short.Short) as p:
        study = lt.Study(
            {t: ct.workload(t, modes, pairs, lt.program(p)) for t in ct.TASKS},
            {19: 201411, 17: 201412}[version],
            32,
            ct.DRIVER,
        )
        study.version = version
        study.prefix = "short"
        runtime.cli(
            study,
            runtime.HERE / f"{choice}_speed{version}",
            partial(lt.report, candidates=short.CANDIDATES),
        )


if __name__ == "__main__":
    main()
