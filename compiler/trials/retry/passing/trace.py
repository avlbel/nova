"""Static direct edges from trial and the loop, before linking (GNU objdump, AMD64)."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from run import study, build_cost as bc

SIG = re.compile(r"^(?:static .*?)?\w+ ((?:fn_|slot_|nv_transfer_)\w+)\((.*)\) \{$", re.M)
INS = re.compile(r"^\s*([0-9a-f]+):\s+(\w+)\s*(.*)$")
REF = re.compile(r"\bR_X86_64_(?:PLT32|PC32)\s+([\w.]+)-0x4$")
CALL = {"call", "callq"}
JUMP = {"jmp", "jmpq"}


def signatures(raw, arm):
    """Use source parameter types, never infer the machine ABI from a name alone."""
    sig = dict(SIG.findall(raw.decode()))
    classes = {}
    for key, args in sig.items():
        first = args.split(",")[0]
        if key.startswith("slot_"):
            assert first in ("S_Wallet *slot", "const S_Wallet *slot")
            classes[key] = "slot"
        elif first.startswith("S_Wallet v_"):
            classes[key] = "value"
        else:
            assert "S_Wallet" not in args and key.startswith("fn_")
            classes[key] = "other"
    assert Counter(classes.values()) == Counter({"value": 22 + 18*(arm == "targeted"),
                                         "slot": 18*(arm in bc.LEVELS), "other": 3})
    return classes


def sections(symbols):
    """Group all aliases. A printed label alone can be misleading after code folding."""
    sizes, labels, names = {}, defaultdict(list), {}
    for line in symbols.splitlines():
        p = line.split()
        if len(p) < 6 or p[-4] != "F":
            continue
        key = p[-3], int(p[0], 16)
        n = int(p[-2], 16)
        name = p[-1]
        assert n and sizes.setdefault(key, n) == n and name not in names
        labels[key].append(name)
        names[name] = key
    starts = sorted(sizes)
    for (a,x), (b,y) in zip(starts, starts[1:]):
        assert a != b or x + sizes[a,x] <= y
    return sizes, {k: "|".join(sorted(v)) for k,v in labels.items()}, names


def instructions(dump, sizes):
    groups = defaultdict(list)
    part = key = None
    for line in dump.splitlines():
        if line.startswith("Disassembly of section "):
            part, key = line.split()[-1].removesuffix(":"), None
            continue
        m = INS.fullmatch(line)
        if not m:
            continue
        pos = int(m[1], 16)
        if (part, pos) in sizes:
            key = part, pos
        if key and key[1] <= pos < key[1] + sizes[key]:
            groups[key].append((pos-key[1], m[2], m[3]))
        else:
            assert m[2] not in CALL | JUMP, line
    assert groups.keys() == sizes.keys()
    return groups


def target(op, operand, here, sizes, labels, names):
    if operand.startswith("*"):
        return "*"
    if "R_X86_64_" in operand:
        # Relocations take precedence over placeholder addresses in the .o.
        ref = REF.search(operand)
        assert ref and not ref[1].startswith("."), operand
        return labels[names[ref[1]]] if ref[1] in names else ref[1]
    addr = int(operand.split()[0],16)
    if op in JUMP and here[1] <= addr < here[1] + sizes[here]:
        return None
    return labels.get((here[0], addr), "?" + operand)


def classify(key, sig):
    if key == "*":
        return "indirect"
    if key.startswith("?"):
        return "unknown"
    if "|" in key:
        return "alias"
    stem, dot, _ = key.partition(".")
    if stem in sig:
        return sig[stem] + ("_clone" if dot else "")
    assert not stem.startswith(("slot_", "fn_", "nv_transfer_")), key
    return "helper"


def analyze(symbols, dump, sig, owner, *, adapter="trial"):
    sizes, labels, names = sections(symbols)
    groups = instructions(dump, sizes)
    bodies = {}
    for k, body in groups.items():
        edges = []
        for offset, op, arg in body:
            if op not in CALL | JUMP:
                continue
            dst = target(op,arg,k,sizes,labels,names)
            if dst:
                edges.append((offset, op, classify(dst, sig), dst))
        bodies[labels[k]] = edges
    # Visit a body once, including tail jumps. Do not follow indirect sites.
    seen, todo = {}, [adapter, owner]
    while todo:
        key = todo.pop()
        if key not in seen and key in bodies:
            seen[key] = bodies[key]
            todo.extend(e[-1] for e in bodies[key])
    assert owner in seen and adapter in seen
    return seen


def scan(archive, controls, cache=None):
    raw, _ = bc.archive_files(archive, bc.modules())
    known = bc.checks(controls, raw)
    with TemporaryDirectory() as work:
        for (task, cc, b, arm), record in sorted(known.items()):
            unit = raw[task,b,arm]
            if cache is None:
                obj, _ = bc.compile_object(Path(work), cc, unit)
                path = Path(work)/"solution.o"
            else:
                path = cache/f"{task}-{cc}-{b}-{arm}.o"
                obj = bc.digest(path.read_bytes())
            assert obj == record["object"]
            def output(*args):
                return sp.check_output(["objdump",*args,path], text=True,
                                       env=dict(os.environ, LC_ALL="C"))
            edges = analyze(output("-t"), output("-drw","--no-show-raw-insn"),
                            signatures(unit,arm), "fn_"+task)
            yield [task,cc,b,arm,obj,edges]


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("checks", type=Path)
    p.add_argument("--cache", type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with study():
        for row in scan(opt.archive,opt.checks,opt.cache):
            print(json.dumps(row, sort_keys=True, separators=(",",":")), flush=True)
