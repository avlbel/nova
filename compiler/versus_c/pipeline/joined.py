"""Separate a joint consumer pass from fusing the whole producer."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.pipeline.inputs import edges, expected
from versus_c.pipeline.join import Joined, Two
from versus_c.pipeline.measure import (
    BRIDGE,
    Case,
    Study,
    HERE,
    TASKS,
    Kernel,
    source,
    manual,
    peer,
    verify,
    samples,
)
from versus_c.pipeline.proofs import typed, ForceSplit
from versus_c.pipeline.validate import series

MODES = {"base": Compiler, "proof": ForceSplit, "two": Two, "joined": Joined}
PEERS = ("cpp", "rust", "go", "goose")


class Program(Kernel):
    def generate(self):
        return MODES[self.mode](self.text).build(True) + BRIDGE


def different_lengths(task, top):
    yield from series(task, top)
    # The backing allocation always has room for n elements per array.
    sites = ("16:17", "17:17", "18:17") if task != "stock" else ("16:17", "16:32", "16:47")
    for n in (1, 3, 257):
        rows = (edges(task, top) * n)[:n]
        for j in sorted({0, n // 2, n - 1}):
            writes = {i: expected(task, row)[0] for i, row in enumerate(rows[:j])}
            for ys, zs in ((j, n), (n, j), (j, j)):
                site = sites[1 if ys == j else 2]
                for cap in (n, j):
                    yield (
                        "P",
                        rows,
                        (cap, 0, 0, n, ys, zs),
                        writes,
                        f"{site}: Nova trap: index out of range",
                    )
            # A longer unused input tail is legal, including a zero-length prefix.
            result = {3 * n: j}
            for i, row in enumerate(rows[:j]):
                for k, value in enumerate(expected(task, row)):
                    result[k * n + i] = value
            yield "P", rows, (j, j, j, j, n, n), result, ""


def suite():
    cases = {}
    for task in TASKS:
        apps = {
            "c": Kernel(manual(task), "c"),
            "cpp": Kernel(manual(task, cpp=True), "cpp"),
            **{mode: Kernel(peer(task, mode), mode) for mode in PEERS if mode != "cpp"},
            **{
                mode: Program(source(task) if mode == "base" else typed(task), mode)
                for mode in MODES
            },
        }
        pairs = tuple(("c", k) for k in apps if k != "base") + (
            ("base", "joined"),
            ("proof", "two"),
            ("two", "joined"),
            ("proof", "joined"),
        )
        cases[task] = Case(apps, samples(task, 201212, 4096), pairs, partial(verify, task))
    return Study(cases, 201212, 60)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--validate" in sys.argv or "--faults" in sys.argv:
        from versus_c.pipeline.validate import cli

        if "--faults" in sys.argv:
            from versus_c.pipeline.faults import damaged, cases

            sys.argv.remove("--faults")
            cli(MODES, damaged, cases=cases, tasks=("blend", "stock"))
        else:
            sys.argv.remove("--validate")
            cli(MODES, typed, cases=different_lengths)
    elif "--verdict" in sys.argv:
        from versus_c.pipeline.verdict import report

        report(suite(), HERE / "joined", "proof", "joined", 0.90, controls=("clock",))
    elif "--budget" in sys.argv:
        from versus_c.pipeline.budget import cli

        sys.argv.remove("--budget")
        cli("join_price", {m: (cls, typed) for m, cls in MODES.items() if m != "base"}, 201213)
    else:
        suite().cli(HERE / "joined")
