"""Look up named calls by section and address, without guessing dynamic frequencies."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from build_cost import archive_files, checks, compile_object, modules

LABEL = re.compile(r"^Disassembly of section (\S+):$")
INS = re.compile(r"^\s*([0-9a-f]+):\s+(\w+)\s+(.*)$")
REF = re.compile(r"R_X86_64_\w+\s+([^+\s-]+)")
TARGET = re.compile(r"<([^>+]+)")
SIGN = re.compile(rb"^\w+ (fn_\w+)\((.*)\) \{", re.M)


def interval(symbols, name):
    regions = []
    for line in symbols.splitlines():
        fields = line.split()
        if len(fields) >= 6 and fields[-1] == name and fields[-4] == "F":
            pos = int(fields[0], 16)
            regions.append((fields[-3], pos, pos + int(fields[-2], 16)))
    (section, begin, end), = regions
    assert end > begin
    return section, begin, end


def body(symbols, dump, name, carried):
    section, lo, hi = interval(symbols, name)
    counts, active, found = Counter(), False, False
    for line in dump.splitlines():
        match = LABEL.match(line)
        if match:
            active = match[1] == section
            continue
        spec = INS.match(line)
        if not active or not spec or not lo <= int(spec[1],16) < hi:
            continue
        found = True
        op, operand = spec[2], spec[3]
        if op not in ("call","jmp","callq","jmpq"):
            continue
        ref = REF.search(operand)
        if ref:
            key = ref[1]
            kind = "value" if key in carried else "other" if key.startswith("fn_") else "external"
        elif operand.startswith("*"):
            kind, key = "indirect", op
        else:
            local = TARGET.search(operand)
            key = local[1] if local else "?"
            if key == name and op.startswith("jmp"):
                continue
            kind = "local"
        counts[kind+":"+key] += 1
    assert found
    return dict(sorted(counts.items()))


def test():
    syms = """00000000 g F .text 0000000a before
0000000a g F .text 00000010 trial
0000001a g F .text 00000005 after"""
    dump = """Disassembly of section .text:
  0: call 5 <before+0x5>  1: R_X86_64_PLT32 fn_x-0x4
  a: call f <trial+0x5>   b: R_X86_64_PLT32 fn_x-0x4
  f: jmp 14 <trial+0xa>  10: R_X86_64_PLT32 fn_y-0x4
 14: call *%rax
 16: jmp a <trial>
 1a: call 1f <after+0x5> 1b: R_X86_64_PLT32 fn_x-0x4
Disassembly of section .text.unlikely:
  a: call f <trial+0x5>   b: R_X86_64_PLT32 fn_x-0x4"""
    assert body(syms,dump,"trial",{"fn_x"}) == {"value:fn_x":1,"other:fn_y":1,"indirect:call":1}


def scan(archive, controls):
    raw, _ = archive_files(archive, modules())
    known = checks(controls, raw)
    with TemporaryDirectory() as work:
        root = Path(work)
        def output(*args):
            return sp.check_output(["objdump",*args,"solution.o"], cwd=root, text=True,
                                   env=dict(os.environ, LC_ALL="C"))
        for (task, cc, block, arm), record in sorted(known.items()):
            unit = raw[task,block,arm]
            obj, _ = compile_object(root,cc,unit)
            assert obj == record["object"]
            carried = {fn.decode() for fn,args in SIGN.findall(unit) if b"S_Wallet " in args}
            assert "fn_apply_event" in carried and "fn_"+task not in carried
            symbols = output("-t")
            dump = output("-drw","--no-show-raw-insn")
            targets = {fn:body(symbols,dump,fn,carried) for fn in ("fn_"+task,"trial")}
            print(json.dumps([task,cc,block,arm,obj,sorted(carried),targets], sort_keys=True),flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("checks", type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    test()
    scan(opt.archive,opt.checks)
