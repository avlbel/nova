"""Re-use #398 measurements with new arms, assignments and journals in one process."""
from argparse import ArgumentParser
from contextlib import contextmanager, ExitStack
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

import passing

HERE = Path(__file__).resolve().parent
LAB = HERE.parent/"limited"
sys.path.insert(0, str(LAB))
import build_cost
import build_report
import gates
import speed

COMPILE = 29181, 29182
NATIVE = 29183, 29184


@contextmanager
def study():
    names = passing.ARMS
    levels = passing.LEVELS
    ratios = [(arm,"stock") for arm in names[1:]] + [(arm,"targeted") for arm in levels]
    with ExitStack() as context:
        context.enter_context(patch.multiple(build_cost, ARMS=names, LEVELS=levels,
                              emit=passing.emit, units=passing.units, SEEDS=COMPILE))
        context.enter_context(patch.multiple(build_report, ARMS=names, LEVELS=levels,
                              SEEDS=COMPILE, RATIOS=ratios))
        context.enter_context(patch.multiple(speed, ARMS=names, LEVELS=levels, HOME=HERE,
                              ALL=("inplace","value",*names), emit=passing.emit, SEEDS=NATIVE))
        context.enter_context(patch.object(gates,"LEVELS",levels))
        yield


def execute():
    parser = ArgumentParser()
    commands = parser.add_subparsers(dest="action",required=True)
    for cmd, fields in [
        ("edge",""), ("check","vectors"), ("prepare","vectors archive checks"),
        ("restore","archive checks"), ("cost","archive checks runs"),
        ("compile-report","checks runs out"), ("measure","vectors checks runs"),
        ("runtime-report","checks runs out"), ("gates","checks runs timings")
    ]:
        sub = commands.add_parser(cmd)
        for key in fields.split():
            sub.add_argument(key, type=Path)
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opt.action == "edge":
        runpy.run_path(str(LAB/"edge.py"), run_name="__main__")
    elif opt.action == "check":
        with patch.multiple(speed.check_native, ARMS=speed.ALL, source=speed.unit):
            speed.check_native.check(speed.inputs(), opt.vectors, range(6))
    elif opt.action == "prepare":
        build_cost.prepare(opt.vectors, opt.archive, opt.checks)
    elif opt.action == "restore":
        raw, _ = build_cost.archive_files(opt.archive, build_cost.modules(), write=True)
        print("objects", len(build_cost.checks(opt.checks, raw)))
    elif opt.action == "cost":
        build_cost.measure(opt.archive, opt.checks, opt.runs)
    elif opt.action == "compile-report":
        print(build_report.process(opt.checks, opt.runs, opt.out))
    elif opt.action == "measure":
        speed.measure(opt.vectors, opt.checks, opt.runs)
    elif opt.action == "runtime-report":
        speed.report(opt.checks, opt.runs, opt.out)
        print((opt.out/"performance.csv").read_text(),end="")
    elif opt.action == "gates":
        import json
        print(json.dumps(gates.evaluate(opt.checks,opt.runs,opt.timings), sort_keys=True))


if __name__ == "__main__":
    with study():
        execute()
