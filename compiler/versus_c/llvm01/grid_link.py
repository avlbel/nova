"""Validate actual ELF addresses and all non-relocated bytes, including main."""

import subprocess as sp

import align_probe as probe
from align_probe import pt, sc
from versus_c.llvm01 import grid_cases as grid

MAIN = 0x1150


def relocations(obj, offset, length):
    text = sp.check_output(["objdump", "-r", "-j", ".text", obj], text=True)
    offsets = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 3 or not fields[1].startswith("R_X86_64_"):
            continue
        at = int(fields[0], 16) - offset
        if not 0 <= at < length:
            continue
        assert fields[1] in (
            "R_X86_64_REX_GOTPCRELX",
            "R_X86_64_PC32",
            "R_X86_64_PLT32",
        )
        offsets.append(at)
    # Pinned body of D106. Only the trap paths reference other symbols.
    assert offsets == [0x7C, 0x86, 0x159, 0x163, 0x171, 0x17B, 0x18A, 0x18F]
    return offsets


def bytes_at(exe, entry):
    base, size, _ = probe.section(exe)
    assert base == 0x1140
    raw = exe.parent / "linked.bin"
    sp.run(["objcopy", "--only-section=.text", "-O", "binary", exe, raw], check=True)
    data = raw.read_bytes()
    assert len(data) == size
    start = MAIN - base
    # In this specific GCC driver a single E8 rel32 calls the kernel.
    driver = bytearray(data[start : start + 0x5D6])
    call = 0x146E - MAIN
    assert len(driver) == 0x5D6 and driver[call] == 0xE8
    operand = driver[call + 1 : call + 5]
    assert MAIN + call + 5 + int.from_bytes(operand, "little", signed=True) == entry
    driver[call + 1 : call + 5] = bytes(4)
    # The LLVM trap paths add stderr to the GOT. The other two GOT
    # entries used by main shift by eight bytes vs C, outside the timer.
    relocs = sp.check_output(["objdump", "-R", exe], text=True)
    for operand_at, symbol in ((0x1288, "stdin"), (0x1640, "stdout")):
        (target,) = [
            int(f[0], 16)
            for line in relocs.splitlines()
            if len(f := line.split()) == 3
            and f[1] == "R_X86_64_GLOB_DAT"
            and f[2].split("@")[0] == symbol
        ]
        i = operand_at - MAIN
        assert (
            operand_at + 4 + int.from_bytes(driver[i : i + 4], "little", signed=True)
            == target
        )
        driver[i : i + 4] = bytes(4)
    return data[entry - base :], sc.digest(driver), size


def describe(folder, name):
    meta, syms = probe.object_info(folder, name)
    assert meta["obj_align"] == 32
    offset, n = meta["offset"], meta["length"]
    original = (folder / "section.bin").read_bytes()[offset : offset + n]
    refs = relocations(folder / "work.o", offset, n)
    return offset, syms, original, refs


def fixed(folder, name, index, info):
    # Compile driver.o once. Reuse D106's exact assembler and fixed linker.
    gap = grid.padding(index, info[0]) if info else index
    if gap:
        pt.shift(folder, name, gap)
    exe = probe.fixed_link(folder, gap)
    main, entry = pt.position(exe, probe.SYMBOL)
    assert main == MAIN
    data, driver, size = bytes_at(exe, entry)
    row = dict(
        gap=gap,
        main=main,
        entry=entry,
        driver_code=driver,
        section=size,
        code="-",
        hot="-",
        first=0,
        second=0,
        last=0,
    )
    if info:
        offset, syms, original, refs = info
        assert entry == grid.address(index)
        symbols = probe.symbols(exe)
        assert symbols == {s: (entry - offset + loc, n) for s, (loc, n) in syms.items()}
        for s in ("first", "second", "last"):
            row[s] = symbols.get("fn_" + s, (0,))[0]
        body = bytearray(data[: len(original)])
        row["hot"] = sc.digest(body[0xE0:0x156])
        for loc in refs:
            body[loc : loc + 4] = original[loc : loc + 4]
        assert body == original
        row["code"] = sc.digest(body)
    return exe, row
