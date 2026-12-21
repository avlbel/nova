"""Prespecified placements for one linker sensitivity test, in bytes."""

GAPS = (0, 16, 32, 48)
PEERS = ("c", "skip", "cpp", "rust", "goose", "llvm")
MODES = (*PEERS, "route", "o1")
LOOPS = {"route": 0xA0, "o1": 0x90}


def matching(gap):
    return (gap + LOOPS["route"] - LOOPS["o1"]) % 64


def pairs():
    for gap in GAPS:
        r, o = f"route{gap}", f"o1{gap}"
        yield "route0", r
        yield "o10", o
        yield r, o
        yield r, f"o1{matching(gap)}"
        for m in PEERS:
            yield f"{m}{gap}", r
