"""Identify the code actually called by the driver. Optional local reassembly."""

import argparse
from pathlib import Path
import re
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.build import HERE, build
from versus_c.bits.cost import NOVA, ROUNDS, SEED, fixtures, pairs
from versus_c.bits.data import plan
from versus_c.bits.factkernels import lower, source, TASKS
from versus_c.bits.layout import symbol
from versus_c.bits.measure import validate
from versus_c.calls.measure import read


def check_body(folder, task, mode, algorithm, cc, row, dump):
    text = source(task, mode)
    build(
        folder, "auto", cc=cc, single=True, text=text, lower=lambda _, s: lower(mode, s, algorithm)
    )
    exe = folder / "app"
    body = symbol(exe, "map_popcount")
    assert all(str(v) == row[k] for k, v in body.items()), (task, mode, cc, algorithm, body, row)
    listing = sp.check_output(
        ["objdump", "-d", "-Mintel", "--no-show-raw-insn", "--disassemble=map_popcount", exe],
        text=True,
    )
    branches = re.findall(r"^\s*[0-9a-f]+:\s+(j\w+|call)\s+(.*)$", listing, re.MULTILINE)
    if dump:
        print(listing)
    return sum(k not in ("jmp", "call") for k, _ in branches), sum(k == "call" for k, _ in branches)


def delta(rows):
    return median(100 * (y / x - 1) for x, y, *_ in rows)


def audit(tmp, cc, algorithm, dump):
    root = HERE / ("facts-" + cc + ("" if algorithm == "auto" else "-" + algorithm))
    symbols = read(root / "symbols.csv")
    results = validate(root, plan(pairs(), ROUNDS, SEED), ROUNDS, SEED, fixtures=fixtures)
    for task in TASKS:
        rows = []
        branches = []
        for mode in NOVA:
            (row,) = [
                s
                for s in symbols
                if s["mode"] == mode and s["task"] == task and s["symbol"] == "map_popcount"
            ]
            assert len(row["body"]) == 64 and int(row["size"]) > 0
            rows.append(row)
            if tmp:
                folder = tmp / root.name / task / mode
                folder.parent.mkdir(exist_ok=True, parents=True)
                branches.append(check_body(folder, task, mode, algorithm, cc, row, dump))
        a, b = rows
        print(
            cc,
            algorithm,
            task,
            "entry",
            a["size"],
            b["size"],
            "same-code",
            a["body"] == b["body"],
            "same-app",
            a["binary"] == b["binary"],
            "branches/calls",
            branches or "unchecked",
        )
        for shape in ("random", "sparse"):
            prefix = task + "_"

            def get(x, y):
                return results[task, prefix + x, prefix + y, shape]

            paired = get(*NOVA)
            effect = delta(paired)
            sides = [delta([r for r in paired if r[2] == k]) for k in (0, 1)]
            control = delta(get("c", "c"))
            win = effect <= -5 and max(sides) < 0 and abs(control) <= 10
            print(
                " ",
                shape,
                "vs C, vs base, AB, BA, C/C",
                *(f"{v:+.2f}" for v in (delta(get("c", "facts")), effect, *sides, control)),
                "passes timing criterion",
                win,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--rebuild", action="store_true")
    a.add_argument("--dump", action="store_true", help="rebuild and print assembly")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for cc in ("cc", "clang"):
        for algorithm in ("auto", "portable", "swar"):
            if args.rebuild or args.dump:
                with tempfile.TemporaryDirectory() as d:
                    audit(Path(d), cc, algorithm, args.dump)
            else:
                audit(None, cc, algorithm, False)
