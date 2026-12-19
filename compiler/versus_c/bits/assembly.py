"""Audit linked entries from a retained build. Counts are static, not hardware counters."""
from collections import Counter
import re
import subprocess as sp

from versus_c.bits.build import digest
from versus_c.bits.kernels import tasks

SELECTED = re.compile(r"(?:.*(?:popcnt|lzcnt|tzcnt).*|bs[fr]|vpr[ol].*|vps[rl]lvq|ro[lr]|call)")


def entries(exe, mode, ops=None, *, include_wrapper=True):
    symbols = {}
    listing = sp.check_output(["nm", "-S", "--defined-only", exe], text=True)
    for line in listing.splitlines():
        bits = line.split()
        if len(bits) == 4 and bits[2] in ("t", "T"):
            symbols[bits[3]] = int(bits[1], 16)
    fingerprint = digest(exe)
    for op in (ops or tasks(mode)):
        public = "map_"+op
        names = [public]
        if mode == "goose":
            if not include_wrapper:
                names.clear()
            names.append("goose_"+public)
        if mode == "go":
            target, = [s for s in symbols if s.startswith("_cgoexp_") and s.endswith("_"+public)]
            names.append(target)
        if "fn_"+public in symbols:
            names.append("fn_"+public)
        for name in names:
            text = sp.check_output(["objdump", "-d", "-Mintel", "--no-show-raw-insn",
                                    "--disassemble="+name, exe], text=True)
            ops_here = re.findall(r"^\s*[0-9a-f]+:\s+(\w+)", text, re.MULTILINE)
            assert ops_here and symbols[name] > 0
            counts = Counter(i for i in ops_here if SELECTED.fullmatch(i))
            selected = " ".join(f"{i}={counts[i]}" for i in sorted(counts))
            yield dict(mode=mode, op=op, symbol=name, size=symbols[name], selected=selected,
                       zmm=int("zmm" in text), ymm=int("ymm" in text), binary=fingerprint)


def audit(tmp, builds):
    rows = []
    for r in builds:
        app = tmp/r["mode"]/"app"
        assert digest(app) == r["binary"]
        rows.extend(entries(app, r["mode"]))
    return rows
