"""Audit selected, adjacent and called functions in a real relocatable object."""

import argparse
import ctypes as C
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

import align_probe as ap
from align_probe import levels, lt, sc, vc, runtime
from loop_probe import MARKER, BACK
from versus_c.llvm01 import isolate, stage_cases

PEER = "fn peer" + ap.SOURCES["refusal"].split("fn work", 1)[1]
ALT = "fn alt" + ap.PLAIN.split("fn work", 1)[1]
RELAY = "\nfn relay(a:&mut Array<Item>)->usize { return peer(&mut a) }\n"
BEFORE = ap.PLAIN.replace("fn work(", PEER + "fn work(")
MODULES = {
    **ap.MODULES,
    "before": BEFORE,
    "after": ap.PLAIN + PEER,
    "calls": BEFORE + RELAY,
    "called": ap.PLAIN + RELAY.replace("peer(", "work("),
    "second": ap.PLAIN + RELAY.replace("peer(", "work(") + ALT,
    "double": ap.PLAIN + PEER + ALT,
}


def expected(name, version, mode):
    if mode == "llvm" or version != 19 or name == "called":
        return ()
    if mode == "solo" and name != "solo":
        return ()
    return {"second": ("alt",), "double": ("work", "alt")}.get(name, ("work",))


def section(path, name):
    out = path.with_suffix(".bin")
    sp.run(["objcopy", "--only-section=" + name, "-O", "binary", path, out], check=True)
    return out.read_bytes()


def relocations(obj):
    # Compare references to the actual diagnostic bytes, including coordinates.
    # Dropping redundant traps can change the ordinal of a private .L.msg.
    symbols = sp.check_output(["objdump", "-t", obj], text=True)
    sections = {}
    messages = {}
    for line in symbols.splitlines():
        fields = line.split()
        if fields and fields[-1].startswith(".L.msg"):
            key = fields[-3]
            if key not in sections:
                sections[key] = section(obj, key)
            start, n = int(fields[0], 16), int(fields[-2], 16)
            data = sections[key][start : start + n]
            assert len(data) == n and data.endswith(b"\0")
            messages[fields[-1]] = sc.digest(data)
    rows = sp.check_output(["objdump", "-r", "-j", ".text", obj], text=True)
    result = []
    for line in rows.splitlines():
        if re.match(r"^[0-9a-f]{16}\s", line):
            at, kind, value = line.split()
            target = re.split("[+-]", value, 1)[0]
            key = messages[target] if target.startswith(".L.msg") else target
            result.append((int(at, 16), kind, value, key + value[len(target) :]))
    return result


def hot(body):
    """The D110 layout, with an explicit check on the new exit target."""
    assert body.count(MARKER) == 1
    offset = body.index(MARKER)
    region = body[offset : offset + 118]
    assert len(region) == 118 and region.endswith(BACK)
    assert region[7:9] == b"\x0f\x84"
    dest = offset + 13 + int.from_bytes(region[9:13], "little", signed=True)
    assert dest in (0x2A, 0x36)
    return offset, dest, region


def calls(tmp, obj, syms):
    normal = "compact"
    count = 0
    for symbol in syms:
        if symbol in ("fn_first", "fn_second", "fn_last"):
            continue
        kind = (
            normal
            if symbol == "fn_peer" or (symbol == "fn_relay" and "fn_peer" in syms)
            else "adjacent"
        )
        count += stage_cases.check(tmp, kind, obj, symbol=symbol)
    lib = C.CDLL(str(obj.with_suffix(".so")))
    for name, mod in (("fn_first", None), ("fn_second", 17), ("fn_last", 3)):
        if name in syms:
            f = getattr(lib, name)
            f.argtypes, f.restype = [C.c_size_t], C.c_size_t
            for x in range(129):
                assert f(x) == (x % mod if mod else x)
                count += 1
    return count


def probe(tmp, version, p):
    inputs = [(x, vc.model("adjacent", x)) for x in ap.cases()]
    rows = []
    for name, text in MODULES.items():
        first = {}
        for mode in p.MODES:
            folder = tmp / (name + "-" + mode)
            build = runtime.build(
                folder, "gcc", lt.program(p)(text, mode), False, vc.driver("adjacent")
            )
            assert p.selected == expected(name, version, mode)
            obj = folder / "work.o"
            syms = ap.symbols(obj)
            linked = ap.linked(folder / "app", syms, inputs)
            start, size, align = ap.section(obj)
            data = section(obj, ".text")
            assert start == 0 and len(data) == size
            refs = relocations(obj)
            checks = calls(folder, obj, syms)
            if mode == "llvm":
                stock = build
            else:
                assert set(first) == set(syms)
            if not p.selected:
                assert all(build[k] == stock[k] for k in ("payload", "obj", "binary"))
            for sym, (at, n) in syms.items():
                body = data[at : at + n]
                selected = sym[3:] in p.selected
                raw = [(r - at, k, v) for r, k, v, _ in refs if at <= r < at + n]
                resolved = [(r - at, k, x) for r, k, _, x in refs if at <= r < at + n]

                def digest(x):
                    return sc.digest(repr(x).encode())

                old = first.setdefault(sym, (body, raw, resolved, at))
                if not selected:
                    assert (body, resolved) == (old[0], old[2]), (
                        name,
                        mode,
                        sym,
                        old[2],
                        resolved,
                    )
                entry = linked["entry"] - syms["fn_work"][0] + at
                loop = dest = 0
                fingerprint = "-"
                if selected:
                    offset, dest, region = hot(body)
                    loop = entry + offset
                    assert align >= 64 and loop % 64 == 0
                    fingerprint = sc.digest(region)
                    base, _, _ = ap.section(folder / "app")
                    image = section(folder / "app", ".text")
                    assert image[loop - base : loop - base + len(region)] == region
                rows.append(
                    dict(
                        module=name,
                        mode=mode,
                        symbol=sym,
                        selected=int(selected),
                        source=build["source"],
                        payload=build["payload"],
                        obj=build["obj"],
                        binary=build["binary"],
                        entry=entry,
                        offset=at,
                        delta=at - old[3],
                        length=n,
                        body=sc.digest(body),
                        raw=digest(raw),
                        resolved=digest(resolved),
                        loop=loop,
                        exit=dest,
                        hot=fingerprint,
                        checks=checks + len(inputs),
                    )
                )
            print(name, mode, p.selected, len(syms), checks + len(inputs), flush=True)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", type=int, required=True, choices=(17, 19))
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if not __debug__ or args.record and args.record.exists():
        parser.error("keep assertions, use a fresh path")
    sc.select(args.version)
    with TemporaryDirectory() as work, levels.profiles(isolate.profile()) as p:
        rows = probe(Path(work), args.version, p)
    if args.record:
        sc.write(args.record, rows)
    else:
        assert sc.read(sc.HERE / f"isolate{args.version}.csv") == [
            {k: str(v) for k, v in row.items()} for row in rows
        ]
    print(
        "verified", len(rows), "symbols", sum(r["selected"] for r in rows), "selected"
    )
