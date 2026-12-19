"""Rebuild report(), verify its published bytes, then compare symbolic disassembly."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.goose.series import HERE, base, build_goose, identify


def normalized(exe, symbol='report'):
    text = sp.check_output(["objdump", "-d", "-Mintel", "--no-show-raw-insn",
                            "--disassemble="+symbol, exe], text=True)
    ops = []
    for line in text.splitlines():
        if not re.match(r"^\s*[0-9a-f]+:\t", line):
            continue
        op = line.split("\t", 1)[1]
        # Keep the resolved symbol and any offset within it.
        if "[rip" in op:
            assert re.search(r"# [0-9a-f]+ <.+>", op)
            op = re.sub(r"\[rip[+-]0x[0-9a-f]+\]", "[rip]", op)
        ops.append(re.sub(r"\b[0-9a-f]+ <", "<", op))
    return ops


def compare(folder, tools):
    identify(tools)
    saved = {(r["task"], r["mode"]): r for r in base.read(HERE/"symbols.csv")
             if r["symbol"] == "report"}
    for task in base.TASKS:
        all_ops = []
        for mode, compiler in tools.items():
            exe, _, _ = build_goose(folder, task, mode, compiler)
            row = next(r for r in base.symbols(exe, task, mode) if r["symbol"] == "report")
            ops = normalized(exe)
            assert saved[task, mode] == {k: str(v) for k, v in row.items()}
            assert len(ops) == row["instructions"]
            all_ops.append(ops)
        assert all_ops[0] == all_ops[1]
        print(task, len(all_ops[0]), sha256("\n".join(all_ops[0]).encode()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", type=Path, required=True)
    parser.add_argument("--tip", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as tmp:
        compare(Path(tmp), dict(tag=args.tag.resolve(), tip=args.tip.resolve()))
