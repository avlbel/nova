"""Cross the neighbor proof with a live exit and with an earlier failing read."""

import argparse
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from varied_fault import exercise, levels, lt, probe, scenario, site, vc, vectors
from versus_c.llvm01 import align_hint, loop_hint, neighbor, unroll


def failing(kind, text, shift):
    for n in range(9):
        rows = [vc.word(i, i * i) for i in range(n)]
        # Every comparison before the first error succeeds, so each store
        # overwrites the same slot. A guard mismatch would change the page.
        for side in (0, 1):
            mark, cap = 3, 3 + n
            start = probe.PAGE - 8 * n if side else 8 * mark
            if shift:
                start += -4 if side else 4
            page = bytearray(b"\xa5" * probe.PAGE)
            buf = pack(f"{n}Q", *rows)
            page[start : start + 8 * n] = buf
            for mode in (0, 1, 2):
                raw = pack("8Q", 0, 0, 0, side, n, mark, cap, mode) + buf
                if n >= 2:
                    loc = site(text, "items[read + 2]")
                    error = f"{loc}: Nova trap: index out of range\n".encode()
                    yield raw, (error, n, mark + n, page)
                elif mode:
                    loc = site(text, "items.truncate(write)")
                    error = f"{loc}: Nova trap: covered stack frame\n".encode()
                    yield raw, (error, 0, mark + n, page)
                else:
                    yield raw, (None, 0, mark, page)


def verify(tmp, version, p):
    original = scenario("adjacent")
    for kind, text, cases in (
        ("adjacent", original, vectors),
        (
            "live",
            original.replace(
                "items.truncate(write)",
                "if read != items.len { return 100 }\n    items.truncate(write)",
            ),
            lambda _, t, shift: vectors("adjacent", t, shift),
        ),
        ("fault", original.replace("items[read + 1]", "items[read + 2]"), failing),
    ):
        ir = exercise(tmp, kind, version, p, text, p.MODES, cases)
        if kind == "live":
            if "loop64" in ir:
                assert ir["loop64"] == ir["quad"]
                continue
            if "aligned" in ir:
                assert ir["aligned"] == ir["quad"]
                continue
            if "single" in ir:
                assert ir["single"] == ir["quad"] == ir["current"]
                continue
            assert ir["trim"] == ir["route"] and ir["joint"] == ir["narrow"]
            if "current" in ir:
                assert ir["current"] == ir["joint"]
        else:
            assert len(set(ir.values())) == len(p.MODES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=int, required=True, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--current", action="store_true")
    choice.add_argument("--unroll", action="store_true")
    choice.add_argument("--aligned", action="store_true")
    choice.add_argument("--loop64", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    lt.lc.sc.select(args.version, args.lib)
    profile = neighbor.CurrentChecked if args.current else neighbor.Checked
    if args.aligned:
        profile = align_hint.Checked
    if args.loop64:
        profile = loop_hint.CostChecked
    with (
        TemporaryDirectory() as work,
        levels.profiles(unroll.Checked if args.unroll else profile) as p,
    ):
        verify(Path(work), args.version, p)
