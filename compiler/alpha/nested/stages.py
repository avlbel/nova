"""Show which stage changed check or emit, independently of the frozen replay."""
from pathlib import Path
import sys

from width import unit
from exercise import ROOT, LAB, digest, source
from transition import responses

STAGES = ("owner", "build", "chain", "wide")


def cases():
    yield "flat", source(LAB/"example"), "00 00 00 00"
    yield "nested", source(ROOT), "22 00 00 00"
    yield "read", (ROOT/"chain/compare.nova").read_bytes(), "22 22 00 00"
    yield "127", unit(1, 127), "00 00 00 00"
    yield "128", unit(1, 128), "02 02 02 00"
    yield "85x2", unit(2, 85), "22 22 00 00"
    large = unit(2, 256)
    yield "256x2", large, "22 22 02 00"
    yield "literal", large.replace(b"p.a.n", b"77", 1), "22 22 02 02"
    yield "257x2", unit(2, 257), "22 22 02 02"


def inspect(root):
    print("case", *STAGES, "source_sha256 body_sha256")
    for label, raw, expected in cases():
        states, bodies = [], set()
        for stage in STAGES:
            check, emit = responses(root/(stage+"-gcc"), raw)
            assert (check, emit) == responses(root/(stage+"-clang"), raw), (label, stage)
            states.append(str(check[0]) + str(emit[0]))
            assert not check[1] and bool(check[2]) == bool(check[0])
            assert bool(emit[1]) != bool(emit[0]) and bool(emit[2]) == bool(emit[0])
            if check[0]:
                assert check == emit, (label, stage)
            if not emit[0]:
                bodies.add(emit[1])
        assert states == expected.split(), (label, states)
        assert len(bodies) == int("00" in states), label
        print(label, *states, digest(raw), digest(bodies.pop()) if bodies else "-")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("python3 -BS stages.py KITS")
    if sys.argv[1] == "--large":
        sys.stdout.buffer.write(unit(2, 256))
    else:
        inspect(Path(sys.argv[1]).resolve())
