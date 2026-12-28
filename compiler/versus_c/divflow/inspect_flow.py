"""Rebuild one kernel per family to see whether GCC and Clang moved the setup."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import subprocess as sp

from kernels import native, HERE, build, ORDINARY, name
from common import TASKS, checked_kit


def disassemble(exe,symbol):
    raw = sp.check_output(["objdump","-d","-Mintel","--no-show-raw-insn",
                           "--disassemble="+symbol,exe],text=True)
    records = []
    for line in raw.splitlines():
        m = re.match(r" *([a-f0-9]+):\s+(\S+)\s*(.*)",line)
        if m:
            a,op,tail=m.groups()
            records.append((int(a,16),op,tail.strip()))
    assert records
    return records


def outline(exe,symbol):
    out=[]
    for pc,op,args in disassemble(exe,symbol):
        if op.startswith("j"):
            parts=args.split()
            if re.fullmatch("[0-9a-f]+",parts[0]) and int(parts[0],16)<pc:
                out.append(f"{pc:x}>{parts[0]}")
        elif op=="call":
            target = args.split("<")[-1].strip(">")
            if target.startswith(("__udiv","fn_")):
                out.append(f"{pc:x}:{target}")
        elif op in ("div","mul","mulx","shrx"):
            out.append(f"{pc:x}:{op}")
    return " ".join(out)


def review(kit, archived):
    checked_kit(kit)
    saved = []
    if archived:
        for folder in ("first","repeat"):
            saved.append({r["name"]:r for r in native.read(HERE/folder/"builds.csv")})
    with TemporaryDirectory() as work:
        for cc in ("gcc","clang"):
            for t in TASKS:
                for mode in ORDINARY:
                    tag = name(cc,t,mode)
                    folder = Path(work)/tag
                    row = build(kit,folder,cc,t,mode)
                    for series in saved:
                        for k in ("source","generated","binary"):
                            assert series[tag][k]==row[k],(tag,k)
                    names = ["apply0"]
                    if mode in ("native","scale"):
                        names = ["fn_edge0" if t=="E" else "fn_run0", "fn_step0","fn_mix0"]
                    for symbol in names:
                        print(tag, symbol, outline(folder/"app",symbol))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("kit",type=Path)
    parser.add_argument("--archived",action="store_true")
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    review(args.kit.resolve(),args.archived)
