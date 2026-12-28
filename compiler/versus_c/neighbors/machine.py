"""Static observations in separate x86-64 objects. Default to read-only replay."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

import timing as t

BUILD = ("cc", "task", "mode", "source", "binary", "size", "text", "lib_text")
C_MODES = ("c", "plain", "desc")
DUMP = ["objdump", "-htdrwz", "--no-show-raw-insn", "-M", "intel"]


def compact(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def reachable(graph, start):
    seen = set()
    todo = [start]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(graph[node])
    return seen


def cycles(graph, live):
    """Each cyclic SCC contains at least one edge to a non-increasing address."""
    reverse = defaultdict(set)
    for pc in live:
        for dest in graph[pc]:
            reverse[dest].add(pc)
    counted = set()
    for pc in sorted(live):
        if pc not in counted and any(dest <= pc for dest in graph[pc]):
            group = reachable(graph, pc) & reachable(reverse, pc)
            if len(group) > 1 or pc in graph[pc]:
                counted.update(group)
                yield sorted(group)


def loop(group, graph, code):
    simd, stores = Counter(), Counter()
    branches, back = Counter(), []
    for pc in group:
        op, args, _ = code[pc]
        for dest in graph[pc]:
            if dest <= pc and dest in group:
                back.append(f"{pc:x}:{op}:{dest:x}")
        if op.startswith(("j", "cmov", "set")) or op in ("cmp", "test"):
            branches[op] += 1
        width = re.search(r"\b([xyz])mm\d+\b", args)
        if width:
            simd[op+"."+width[1]] += 1
            if re.fullmatch(r"v?mov\w+", op) and re.match(r"[XYZ]MMWORD PTR ", args):
                stores[op+"."+width[1]] += 1
    return dict(n=len(group), back=sorted(back), control=branches, simd=simd, stores=stores)


def body(code, section, offset, size, symbols):
    graph = {pc: set() for pc in code}
    sites = {}
    pcs = sorted(code)
    assert pcs[0] == offset
    for i, pc in enumerate(pcs):
        op, args, reloc = code[pc]
        if i+1 < len(pcs) and op not in ("jmp", "ret", "retq", "ud2", "hlt"):
            graph[pc].add(pcs[i+1])
        if op != "call" and not op.startswith("j"):
            continue
        # The displayed immediate at a relocation is a placeholder, often pc+5.
        target = "?"
        if reloc:
            name, addend = re.fullmatch(r"([.\w$]+)([+-]0x[\da-f]+)?", reloc).groups()
            if name.startswith(".text"):
                # Direct near branch with a trailing rel32 displacement.
                target = symbols.get((name, int(addend or "0", 0)+4), "?"+reloc)
            else:
                target = name
        elif match := re.match(r"([\da-f]+)\s+<", args):
            dest = int(match[1], 16)
            if op != "call" and dest in graph:
                graph[pc].add(dest)
                continue
            target = symbols.get((section, dest), "?")
        sites[pc] = [pc, op, target]
    live = reachable(graph, offset)
    return dict(section=section, offset=offset, size=size,
                sites=[site for pc, site in sites.items() if pc in live],
                loops=[loop(group, graph, code) for group in cycles(graph, live)])


def decode(dump):
    """GNU objdump -htdrwz. Bound functions by STT_FUNC sizes, excluding padding."""
    assert "file format elf64-x86-64" in dump
    sections = {s: int(n, 16) for s, n in re.findall(
        r"^\s*\d+\s+(\.text(?:\.\S+)?)\s+([0-9a-f]+)\s+", dump, re.M)}
    functions = re.findall(
        r"^([0-9a-f]+)\s+\w+\s+F\s+(\.text\S*)\s+([0-9a-f]+)\s+(?:\.hidden )?(\S+)$",
        dump, re.M)
    symbols = {(s, int(a, 16)): name for a, s, n, name in functions}
    code = defaultdict(dict)
    section = None
    for line in dump.splitlines():
        if line.startswith("Disassembly of section "):
            section = line.split()[-1][:-1]
        elif section in sections and (m := re.match(r"^\s*([0-9a-f]+):\s+(.+)$", line)):
            pc = int(m[1], 16)
            parts = re.split(r"\s+[0-9a-f]+:\s+R_X86_64_\w+\s+", m[2])
            instruction = re.sub(r"^\{(?:vex3?|evex)\}\s+", "", parts[0])
            ins = instruction.split("#")[0].strip().split(None, 1)
            assert pc not in code[section] and len(parts) <= 2
            code[section][pc] = ins[0], ins[1] if len(ins) > 1 else "", "".join(parts[1:])
    bodies = {}
    for a, s, n, name in functions:
        start, size = int(a, 16), int(n, 16)
        assert name not in bodies and 0 < size <= sections[s]-start
        rows = {pc: row for pc, row in code[s].items() if start <= pc < start+size}
        bodies[name] = body(rows, s, start, size, symbols)
    return sections, bodies


def packed(loop):
    # A packed qword predicate and a vector store in the same cyclic component.
    return any(re.fullmatch(r"v?pcmp\w*q\.[xyz]", op) for op in loop["simd"]) and bool(loop["stores"])


def summarize(bodies, i):
    entry = f"apply{i}"
    graph = {name: {s[2] for s in b["sites"] if s[2] in bodies} for name, b in bodies.items()}
    active = reachable(graph, entry)
    sites = [s for name in active for s in bodies[name]["sites"]]
    loops = [l for name in active for l in bodies[name]["loops"]]
    counts = sum((Counter(l["control"]) for l in loops), Counter())
    return dict(path=" ".join(sorted(active)), local=int(bool(bodies[entry]["loops"])),
                to_fn=int(any(name.startswith("fn_") for name in active)),
                calls=sum(op == "call" for _, op, _ in sites),
                unknown=sum(target.startswith("?") for _, _, target in sites),
                loops=len(loops), jcc=sum(v for k, v in counts.items() if k.startswith("j") and k != "jmp"),
                cmov=sum(v for k, v in counts.items() if k.startswith("cmov")),
                simd=sum(sum(l["simd"].values()) for l in loops),
                stores=sum(sum(l["stores"].values()) for l in loops),
                packed=int(any(map(packed, loops))),
                fn_packed=int(any(packed(l) for k, b in bodies.items() if k.startswith("fn_")
                                  for l in b["loops"])))


def inspect(folder, build, i, source, version):
    obj = folder/f"lib{i}.o"
    unit = obj.with_suffix(".c").read_text()
    raw = obj.read_bytes()
    dump = sp.check_output([*DUMP, obj.name], cwd=folder, text=True, env=dict(os.environ, LC_ALL="C"))
    sections, bodies = decode(dump)
    # Exclude support code in the preamble, e.g. narrow() also mentions overflow.
    match = re.search(r"\bfn_(?:run|edge)\d+\s*\([^;{}]*\)\s*\{", unit)
    assert bool(match) == (build["mode"] not in C_MODES)
    implementation = unit[match.end():] if match else ""
    # On these 16 programs the only unsigned arithmetic is addition.
    overflow = implementation.count('"overflow"') + implementation.count("nv_unsigned(")
    row = {k: build[k] for k in BUILD}
    row.update(i=i, input=t.digest(source), unit=t.digest(unit), obj=t.digest(raw), objdump=version,
               sections=compact(sections), bodies=compact(bodies),
               c_index=implementation.count("index_of("), c_overflow=overflow,
               o_index=int(b"index out of range\0" in raw), o_overflow=int(b"overflow\0" in raw),
               trap=int(b"Nova trap:" in raw), **summarize(bodies, i))
    row = {k: str(v) for k, v in row.items()}
    return dict(**row, checksum=t.digest(compact(row)))


def applications():
    assert t.FLAGS == ["-O3", "-march=native"]
    for cc in t.CC:
        for (task, mode), source in t.matrix(cc).items():
            if mode not in t.EXTERNAL:
                assert len(source) == 8
                yield (cc, task, mode), source


def collect(kit):
    t.checked_kit(kit)
    version = sp.check_output(["objdump", "--version"], text=True).splitlines()[0]
    rows = []
    with TemporaryDirectory() as work:
        for key, source in applications():
            folder = Path(work)/"_".join(key)
            build = t.build(kit, folder, *key, source)
            rows.extend(inspect(folder, build, i, text, version) for i, text in enumerate(source))
    return rows


def verify(rows, series=()):
    assert len(rows) == 288 and len({row["objdump"] for row in rows}) == 1
    fields = ("local", "to_fn", "calls", "unknown", "loops", "jcc", "cmov", "simd", "stores",
              "packed", "fn_packed", "c_index", "c_overflow", "o_index", "o_overflow", "trap")
    print("cc task mode lib_text", *fields)
    groups = [rows[a:a+8] for a in range(0, len(rows), 8)]
    for (key, source), block in zip(applications(), groups, strict=True):
        cc, task, mode = key
        build = {k: block[0][k] for k in BUILD}
        assert (cc, task, mode) == tuple(build[k] for k in ("cc", "task", "mode"))
        assert build["source"] == t.native.source_hash(source)
        assert 0 < int(build["text"]) <= int(build["size"])
        for run in series:
            assert all(str(run.builds[key][k]) == value for k, value in build.items()), key
        length = 0
        for i, row in enumerate(block):
            assert row["checksum"] == t.digest(compact({k: v for k, v in row.items() if k != "checksum"}))
            assert all(row[k] == value for k, value in build.items())
            assert row["i"] == str(i) and row["input"] == t.digest(source[i])
            assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("unit", "binary", "obj"))
            if mode in C_MODES:
                assert row["unit"] == row["input"]
            sections, bodies = (json.loads(row[k]) for k in ("sections", "bodies"))
            length += sum(sections.values())
            if mode not in ("c", "plain"):
                name = "fn_ref" if mode == "desc" else "fn_edge" if task == "E" else "fn_run"
                assert name+str(i) in bodies
            for b in bodies.values():
                assert 0 <= b["offset"] < b["offset"]+b["size"] <= sections[b["section"]]
                for l in b["loops"]:
                    assert l["back"] and sum(l["simd"].values()) <= l["n"] <= b["size"]
                    assert Counter(l["stores"]) <= Counter(l["simd"])
            assert all(row[k] == str(v) for k, v in summarize(bodies, i).items())
        assert length == int(build["lib_text"]), key
        print(*key, length, *(sum(int(row[k]) for row in block) for k in fields))


def check():
    """Synthetic relocations, inline loop, dead symbol, padding and a backward non-loop."""
    dump = """lib0.o:  file format elf64-x86-64
  0 .text 00000040 0
  1 .text.unlikely 00000005 0
0000 g     F .text 00000010 fn_edge0
0010 g     F .text 00000020 apply0
0000 l     F .text.unlikely 00000005 apply0.cold
Disassembly of section .text:
 0: vpcmpeqq ymm3,ymm1,ymm2
 4: vmovdqu YMMWORD PTR [rsi+rax*8],ymm1
 9: jne 0 <fn_edge0>
 b: ret
10: call 15 <apply0+0x5>  11: R_X86_64_PLT32 fn_edge0-0x4
15: je 1b <apply0+0xb>  17: R_X86_64_PC32 .text.unlikely-0x4
1b: vmovdqu XMMWORD PTR [rsp],xmm2
20: je 2a <apply0+0x1a>
22: inc rax
25: jne 22 <apply0+0x12>
27: ret
2a: jmp 27 <apply0+0x17>
30: jmp 0 <fn_edge0>
Disassembly of section .text.unlikely:
 0: call 5 <apply0.cold+0x5>  1: R_X86_64_PLT32 abort-0x4
"""
    facts = summarize(decode(dump)[1], 0)
    assert facts == dict(path="apply0 apply0.cold fn_edge0", local=1, to_fn=1, calls=2, unknown=0,
                         loops=2, jcc=2, cmov=0, simd=2, stores=1, packed=1, fn_packed=1)
    inline = dump.replace("call 15 <apply0+0x5>  11: R_X86_64_PLT32 fn_edge0-0x4", "nop")
    facts = summarize(decode(inline)[1], 0)
    assert facts["loops"] == facts["fn_packed"] == 1
    assert facts["simd"] == facts["to_fn"] == facts["packed"] == 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--kit", type=Path)
    p.add_argument("--new", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--first", type=Path)
    p.add_argument("--repeat", type=Path)
    args = p.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kit) or args.new and any(
            (args.archive, args.first, args.repeat)):
        p.error("keep assertions, use --kit and --new together, separate from replay")
    check()
    if args.new:
        if args.new.exists():
            raise FileExistsError(args.new)
        data = collect(args.kit.resolve())
        verify(data)
        t.native.write(args.new, data)
        assert t.native.read(args.new) == data
    else:
        first = t.replay(args.first or t.HERE/"first", False)
        repeat = t.replay(args.repeat or t.HERE/"repeat", True)
        assert first.machine == repeat.machine
        verify(t.native.read(args.archive or t.HERE/"machine.csv"), (first, repeat))
        print("matched 36 applications against both timing archives")
