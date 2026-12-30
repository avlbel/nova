"""Static audit for the recorded x86-64 objects only. No timing or inference of traffic."""
from itertools import product
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from histogram import BASE, HERE, SEEDS, base, checked, digest, inc, old


def transform(src, hist):
    def edit(before, after, count=1):
        nonlocal src
        assert src.count(before) == count, before
        src = src.replace(before, after)

    if not hist:
        edit("blanks, high;", "blanks, unused, high;")
        return src + '\n_Static_assert(sizeof(Stats)==136, "padded");\n'
    edit("in_word, hist[6], high;", "in_word, high;")
    edit(", size_t byte) {", ", size_t byte, size_t *hist) {", 2)
    edit("++s->hist[", "++hist[")
    edit("Stats s = {0};", "Stats s = {0};\n    size_t hist[6] = {0};")
    edit(", data[i]);", ", data[i], hist);", 2)
    edit("s.hist[", "hist[", 5)
    return src + '\n_Static_assert(sizeof(Stats)==88 && sizeof(size_t[6])==48, "separate");\n'


def parse(asm):
    assert asm.count("<profile>:") == 1
    code = {}
    for line in asm.split("<profile>:")[1].strip().splitlines():
        # GNU objdump --no-show-raw-insn -Mintel --disassemble=profile
        if not line.strip():
            continue
        address, insn = line.split(":", 1)
        pc = int(address.strip(), 16)
        op, _, args = insn.split("#")[0].strip().partition(" ")
        assert pc not in code
        assert re.fullmatch(r"[a-z0-9]+", op) and op not in ("call", "loop", "ud2")
        code[pc] = (op, args.strip())
    assert list(code) == sorted(code) and code
    return code


def loops(code):
    edges = {}
    addresses = list(code)
    for i, (pc, (op, args)) in enumerate(code.items()):
        targets = set()
        if op.startswith("j"):
            m = re.fullmatch(r"([0-9a-f]+) <profile(?:\+0x[0-9a-f]+)?>", args)
            assert m, args
            targets.add(int(m[1], 16))
        if op not in ("ret", "jmp"):
            assert i+1 < len(addresses)
            targets.add(addresses[i+1])
        assert targets <= code.keys()
        edges[pc] = targets

    def reachable(pc):
        seen, todo = set(), list(edges[pc])
        while todo:
            target = todo.pop()
            if target not in seen:
                seen.add(target)
                todo.extend(edges[target])
        return seen

    entry = addresses[0]
    cycles = {pc for pc in reachable(entry) if pc in reachable(pc)}
    assert cycles
    return cycles


def stack_base(code, cycles):
    # Audited paths in these objects; reject other aliases rather than infer
    # a general-purpose x86 data flow from the disassembly.
    paths = {
        (0x2f, "rdi,[rsp-0x8]"): [],
        (0x35, "r15,[rsp-0x30]"): [(0x46, "rdx"), (0x78, "r12")],
        (0x39, "r12,[rsp-0x30]"): [(0x4f, "rdx"), (0x74, "r14")],
    }
    regs = {
        "rdi": ("rdi", "edi", "di", "dil"),
        "rdx": ("rdx", "edx", "dx", "dl"),
        **{r: (r, r+"d", r+"w", r+"b") for r in ("r12", "r14", "r15")},
    }
    aliases = [(pc, args) for pc, (op, args) in code.items()
               if op == "lea" and ",[rsp" in args]
    if not aliases:
        return [], "rsp"
    [(start, addr)] = aliases
    chain = paths[start, addr]
    reg = addr.split(",")[0]
    prev = start
    for end, dest in chain + [(max(cycles)+1, None)]:
        for pc, (op, args) in code.items():
            if prev < pc < end:
                assert args.split(",")[0] not in (*regs[reg], "rsp", "esp")
                if dest:
                    assert not op.startswith("j")
        if dest:
            assert code[end] == ("mov", dest+","+reg) and end < min(cycles)
            aliases.append((end, dest+","+reg))
            prev, reg = end, dest
    assert start < min(cycles)
    return aliases, reg


def stack_ops(code):
    cycles = loops(code)
    aliases, base_reg = stack_base(code, cycles)
    wide, updates = [], []
    for pc in sorted(cycles):
        op, args = code[pc]
        if op == "inc" and "QWORD PTR [" in args and "*8" in args:
            assert args.startswith(("QWORD PTR [rsp+", f"QWORD PTR [{base_reg}+"))
            updates.append(f"{pc:x} {op} {args}")
        m = re.search(r"([XYZ])MMWORD PTR \[(.*?)\]", args)
        if not m or m[2].startswith("rip+"):
            continue
        assert m[2].startswith("rsp") or m[2] == base_reg, (pc, op, args)
        assert op.startswith("vmov")
        wide.append(f"{pc:x} {op} {args}")
    return dict(wide=wide, indexed=updates, aliases=aliases, cycle_sites=len(cycles))


def audit():
    raw, refs, objects = checked()
    for n in BASE:
        raw["pad_"+n] = transform(raw[n], False)
        raw["apart_"+n] = transform(raw["hist_"+n], True)
    feed, reply = base.cases()
    for cc, n in product(base.CC, raw):
        with TemporaryDirectory() as work:
            wd = Path(work)
            bininfo = inc.machine(wd, cc, n, raw, refs)
            data = stack_ops(parse(old.run(wd, "objdump", "-d", "--no-show-raw-insn",
                                           "-Mintel", "--disassemble=profile", "solution.o")))
            for k in ("source", "object", "sha", "text"):
                data[k] = bininfo[k]
            assert data["source"] == digest(raw[n].encode())
            if (cc, n) in objects:
                assert data["object"] == objects[cc,n]
                for seed in SEEDS:
                    rows = old.table(HERE/f"histogram/builds-{seed}.csv")
                    [saved] = [r for r in rows if (r["cc"],r["name"]) == (cc,n)]
                    assert data["sha"] == saved["sha"] and data["object"] == saved["object"]
            else:
                for san in (False, True):
                    check = inc.machine(wd, cc, n, raw, refs, verify=True, san=san)
                    if not san:
                        assert check["object"] == data["object"]
                    p = sp.run([wd/"exec"], input=feed, cwd=wd, capture_output=True,
                               env=old.CHECK_ENV, timeout=60)
                    assert not p.returncode and not p.stderr and p.stdout == reply
                data.update(cases_per_mode=70, reply=digest(reply),
                            passed=not data["wide"] and bool(data["indexed"]) == n.startswith("apart_"))
            print(json.dumps(dict(cc=cc, name=n, **data), sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    audit()
