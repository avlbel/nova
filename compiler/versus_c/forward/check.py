"""Check an existing build outside the timing series, without changing its files."""
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.forward.build import programs
from versus_c.forward.variants import FILTERS


def edges(task):
    lo, hi, top = -(2**31), 2**31-1, 2**64-1
    fmt, rows, value = {
        "sign": ("<i", [0, hi, lo, -1, 1], lambda x: int(x > 0)),
        "range": ("<i", [hi, 0, lo, -1, 6, 7], lambda x: int(x in range(7))),
        "wide": ("<Q", [0, 4, 3, 10, 11, top], lambda x: int(x in range(4, 11))),
        "cells": ("<QQ", [(3, top), (4, 8), (4, 7), (top, top), (0, 0)],
                  lambda x: int(x[0] >= 4 and x[1] >= 8)),
        "flights": ("<QQ", [(23, 999), (0, 1000), (23, 2000), (1, 0)],
                    lambda x: (x[0]+1)*x[1] if x[1] >= 1000 else 0),
    }[task]
    for n in (0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 257):
        yield fmt, (rows * (n // len(rows) + 1))[:n], value
    for item in rows[:2]:
        yield fmt, [item]*64, value


def check(root, path):
    checked = 0
    for task in (*FILTERS, "flights"):
        d = root / task
        for fmt, rows, value in edges(task):
            raw = b"".join(struct.pack(fmt, *x) if isinstance(x, tuple) else struct.pack(fmt, x)
                           for x in rows)
            path.write_bytes(raw)
            expected = sum(map(value, rows))
            for cc, mode, opt in programs(task):
                exe = d / f"{cc}-{mode}-{opt}"
                sp.check_output([exe, path, str(len(rows)), str(expected), "1", str(len(raw))])
                checked += 1
        for cc in ("gcc", "clang"):
            for opt in ("native", "v3", "scalar"):
                suffix = "" if task == "flights" else "_bound"
                if opt == "native" and suffix:
                    suffixes = ("", suffix)
                else:
                    suffixes = (suffix,)
                for s in suffixes:
                    a, b = [d / f"{cc}-{mode}{s}-{opt}" for mode in ("stream", "zero")]
                    print(task, cc, opt, "stream"+s, "identical" if a.read_bytes() == b.read_bytes()
                          else "different")
    print("checked", checked)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp) / "data.bin")
