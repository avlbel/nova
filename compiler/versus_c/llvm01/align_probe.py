"""Check ELF placement, function bytes and full output without timing comparisons."""

import argparse
from array import array
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from neighbor_cost import sc, SOURCES
import place_time as pt
from unroll_time import GAPS, ct, levels, lt, runtime, vc, KIND
from versus_c.llvm01 import align_hint

SYMBOL = "fn_work"
PLAIN = SOURCES[KIND]
PRE = "fn first(x: usize) -> usize { return x }\n"
OTHER = "fn second(x: usize) -> usize { return x % 17 }\n"
POST = "\nfn last(x: usize) -> usize { return x % 3 }\n"
MODULES = {"solo": PLAIN, "one": PRE + PLAIN + POST, "two": PRE + OTHER + PLAIN + POST}


def cases():
    yield from vc.boundaries(KIND)
    for n in (257, 4097):
        for phase in range(8):
            stock = vc.LOW
            x = array("Q", [vc.word(0, stock)])
            for i in range(n - 1):
                if i % 8 == phase:
                    stock = vc.HIGH if stock == vc.LOW else vc.LOW
                x.append(vc.word(i + 1, stock))
            assert vc.model(KIND, x)[0] == (n - 1) // 8
            yield x


def symbols(path):
    out = sp.check_output(["nm", "-n", "-S", path], text=True)
    return {
        f[3]: (int(f[0], 16), int(f[1], 16))
        for line in out.splitlines()
        if len(f := line.split()) == 4 and f[2] == "T" and f[3].startswith("fn_")
    }


def section(path):
    out = sp.check_output(["objdump", "-h", path], text=True)
    (row,) = [
        line.split() for line in out.splitlines() if line.split()[1:2] == [".text"]
    ]
    return int(row[3], 16), int(row[2], 16), 2 ** int(row[6].split("**")[1])


def object_info(folder, name):
    path = folder / "work.o"
    addr, size, align = section(path)
    assert addr == 0
    syms = symbols(path)
    wanted = {
        "solo": ["work"],
        "one": ["first", "work", "last"],
        "two": ["first", "second", "work", "last"],
    }[name]
    assert list(syms) == ["fn_" + s for s in wanted]
    raw = folder / "section.bin"
    sp.run(["objcopy", "--only-section=.text", "-O", "binary", path, raw], check=True)
    data = raw.read_bytes()
    assert len(data) == size
    start, count = syms[SYMBOL]
    body = data[start : start + count]
    # The archived quad kernel adds four at +0xe0 and jumps back from +0x154.
    assert count == len(body) == 403
    assert body[0xE0:0xE4] == bytes.fromhex("49 83 c0 04")
    assert body[0x154:0x156] == bytes.fromhex("eb 8a")
    return dict(
        obj_text=size, obj_align=align, offset=start, length=count, body=sc.digest(body)
    ), syms


def fixed_link(folder, gap):
    dest = folder / f"fixed{gap}"
    dest.mkdir()
    command = ["gcc", *runtime.FLAGS, "-Wl,--section-start=.text=0x1140", "driver.o"]
    if gap:
        command.append(f"{gap}/gap.o")
    sp.run(
        [*command, "work.o", "-lm", "-ldl", "-lpthread", "-o", dest / "app"],
        cwd=folder,
        check=True,
    )
    return dest / "app"


def linked(exe, expected, inputs):
    main, entry = pt.position(exe, SYMBOL)
    addr, size, align = section(exe)
    syms = symbols(exe)
    base = entry - expected[SYMBOL][0]
    assert syms == {s: (offset + base, n) for s, (offset, n) in expected.items()}
    for x, y in inputs:
        assert ct.invoke(exe, x, 2)[0] == y
    return dict(
        elf=exe.stat().st_size,
        binary=sc.digest(exe.read_bytes()),
        text_start=addr,
        text=size,
        alignment=align,
        main=main,
        first=syms.get("fn_first", (0,))[0],
        second=syms.get("fn_second", (0,))[0],
        entry=entry,
        loop=entry + 0xE0,
        last=syms.get("fn_last", (0,))[0],
        checks=len(inputs),
    )


def probe(tmp, version, p):
    reference = {
        int(r["gap"]): r
        for r in sc.read(sc.HERE / f"unroll_quad{version}/builds.csv")
        if (r["case"], r["tool"], r["base"]) == ("low", "gcc", "quad")
    }
    inputs = [(x, vc.model(KIND, x)) for x in cases()]
    assert len(inputs) == 24
    placements = {int(r["entry"]) % 64 for g, r in reference.items() if g in (0, 32)}
    assert placements == {0, 32}
    rows = []
    for name, text in MODULES.items():
        for mode in ("quad", "aligned"):
            folder = tmp / (name + mode)
            built = runtime.build(
                folder, "gcc", lt.program(p)(text, mode), False, vc.driver(KIND)
            )
            meta, syms = object_info(folder, name)
            if mode == "aligned":
                assert meta["obj_align"] == 32
            for gap in GAPS:
                for layout, exe in (
                    ("normal", pt.shift(folder, mode, gap)),
                    ("fixed", fixed_link(folder, gap)),
                ):
                    info = linked(exe, syms, inputs)
                    driver = sc.digest((folder / "driver.o").read_bytes())
                    assert driver == reference[gap]["driver_obj"]
                    if name == "solo" and mode == "quad" and layout == "normal":
                        for k in ("source", "payload", "obj"):
                            assert built[k] == reference[gap][k]
                        for k in ("main", "entry", "binary"):
                            assert str(info[k]) == reference[gap][k]
                    if mode == "aligned":
                        assert info["entry"] % 64 in placements
                    if layout == "fixed":
                        assert info["text_start"] == 0x1140
                    rows.append(
                        dict(
                            module=name,
                            mode=mode,
                            layout=layout,
                            gap=gap,
                            source=built["source"],
                            payload=built["payload"],
                            obj=built["obj"],
                            driver=driver,
                            **meta,
                            **info,
                        )
                    )
    assert len(rows) == 48 and len({r["body"] for r in rows}) == 1
    assert len({r["main"] for r in rows if r["layout"] == "fixed"}) == 1
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if not __debug__ or (args.record and args.record.exists()):
        parser.error("keep assertions, use a fresh path")
    sc.select(args.version)
    with TemporaryDirectory() as work, levels.profiles(align_hint.Profile) as p:
        rows = probe(Path(work), args.version, p)
    if args.record:
        sc.write(args.record, rows)
    else:
        saved = sc.read(sc.HERE / f"align{args.version}.csv")
        assert saved == [{k: str(v) for k, v in row.items()} for row in rows]
    print(
        args.version,
        len(rows),
        sum(r["checks"] for r in rows),
        "checked",
        sorted({r["entry"] for r in rows if r["mode"] == "aligned"}),
    )


if __name__ == "__main__":
    main()
