"""Verify loop placement on the object and the linked executable, never on IR alone."""

import argparse
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import align_probe as probe
from align_probe import levels, lt, runtime, sc, vc, KIND
from versus_c.llvm01 import loop_hint, grid_cases as grid

MARKER = bytes.fromhex("49 83 c0 04")
BACK = bytes.fromhex("eb 8a")


def loop_bytes(folder):
    obj = folder / "work.o"
    addr, size, align = probe.section(obj)
    assert addr == 0
    symbols = probe.symbols(obj)
    start, n = symbols[probe.SYMBOL]
    raw = folder / "raw"
    sp.run(["objcopy", "--only-section=.text", "-O", "binary", obj, raw], check=True)
    data = raw.read_bytes()
    assert len(data) == size
    body = data[start : start + n]
    assert len(body) == n and body.count(MARKER) == 1
    offset = body.index(MARKER)
    loop = body[offset : offset + 118]
    # The short backward jump must target the add at the start of these bytes.
    assert len(loop) == 118 and loop.endswith(BACK)
    # The forward conditional exits to the same instruction before padding.
    # Check its exact target before excluding only the relative displacement.
    assert loop[7:9] == bytes.fromhex("0f 84")
    assert offset + 13 + int.from_bytes(loop[9:13], "little", signed=True) == 0x36
    return dict(
        section=size,
        alignment=align,
        offset=start,
        length=n,
        body=sc.digest(body),
        loop_offset=offset,
        hot=sc.digest(loop),
        normalized=sc.digest(loop[:9] + loop[13:]),
    ), symbols


def check(tmp, version, p):
    reference = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"align{version}.csv")
        if r["layout"] == "normal" and r["gap"] == "0"
    }
    inputs = [(x, vc.model(KIND, x)) for x in vc.boundaries(KIND)]
    inputs.extend((x, y) for x, y, _ in grid.samples(True).values())
    rows = []
    for name, text in probe.MODULES.items():
        for mode in ("quad", "aligned", *loop_hint.EXTRAS):
            kernel = lt.program(p)(text, mode)
            folder = tmp / (name + mode)
            build = runtime.build(folder, "gcc", kernel, False, vc.driver(KIND))
            meta, symbols = loop_bytes(folder)
            linked = probe.linked(folder / "app", symbols, inputs)
            start = meta["offset"] + meta["loop_offset"]
            actual = linked["entry"] + meta["loop_offset"]
            assert actual % meta["alignment"] == start % meta["alignment"]
            enough = meta["alignment"] >= 64 and start % 64 == 0
            metadata = b"llvm.loop.align" in p.ir
            if mode in ("quad", "aligned"):
                old = reference[name, mode]
                assert all(
                    build[k] == old[k] for k in ("source", "payload", "obj", "binary")
                )
                assert meta["body"] == old["body"]
            rows.append(
                dict(
                    module=name,
                    mode=mode,
                    source=build["source"],
                    payload=build["payload"],
                    optimized=p.optimized,
                    metadata=metadata,
                    obj=build["obj"],
                    binary=build["binary"],
                    **meta,
                    entry=linked["entry"],
                    loop=actual,
                    checks=linked["checks"],
                    enough=enough,
                )
            )
    assert len({r["normalized"] for r in rows}) == 1
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--record", type=Path)
    a = parser.parse_args()
    if not __debug__ or (a.record and a.record.exists()):
        parser.error("keep assertions, use fresh files")
    sc.select(a.version)
    with TemporaryDirectory() as work, levels.profiles(loop_hint.Checked) as p:
        rows = check(Path(work), a.version, p)
    if a.record:
        sc.write(a.record, rows)
    else:
        stored = sc.read(sc.HERE / f"loop_probe{a.version}.csv")
        assert stored == [{k: str(v) for k, v in row.items()} for row in rows]
    print(a.version, len(rows), "builds", sum(r["checks"] for r in rows), "checks")
    for row in rows:
        print(
            row["module"],
            row["mode"],
            row["metadata"],
            row["alignment"],
            row["offset"],
            row["length"],
            row["loop_offset"],
            row["enough"],
            row["hot"][:10],
        )


if __name__ == "__main__":
    main()
