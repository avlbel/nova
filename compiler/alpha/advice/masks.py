"""Second-stage coverage of the entire eight-edit budget after indexing."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from audit import verify_build, verify_a3
from samples import INSERT, changed, check, expected

BEGIN = """struct State { count: usize }
struct Data { tag: bool }
fn start() -> State { return State { count: 0 } }
fn feed(s: State, b: &Array<usize>, out: &mut Array<usize>) -> State { return s }
fn finish(s: State, out: &mut Array<usize>) -> usize { return 0 }
fn stamp(n: bool, log: &mut Array<i32>) { log.push(1) }
fn record(n: usize, log: &mut Array<i32>) -> usize { return n }
"""
END = """    return 7
}
// A forward link after the rejected function has an independent result.
fn after() -> i32 { return later() }
fn later() -> i32 { return 1 }
"""


def module(mask):
    assert 0 <= mask < 256
    parts = [BEGIN]
    # Widen both tables, keep the same names in earlier bodies.
    for i in range(32):
        parts.append(f"fn earlier{i}(dst: usize) -> usize {{ return dst }}\n")
    params = ", ".join(f"p{k}: i32" for k in range(32))
    parts.append(f"fn relay({params}, n: usize, x: Data, dst: &mut Array<i32>) -> i32 {{\n")
    for i in range(8):
        name, arg = ("record", "(n)") if i % 2 else ("stamp", "(x.tag)")
        prefix = "&mut " if mask & (1 << i) else "@"
        parts.append(f"    ({name})({arg}, // позиция {i} → dst\n"
                     f"        {prefix}dst)\n    (dst.push(({5 + i})))\n")
    parts.append(END)
    pieces = "".join(parts).replace("\n", "\r\n").encode().split(b"@")
    offsets = tuple(sum(map(len, pieces[:i])) for i in range(1, len(pieces)))
    return b"".join(pieces), offsets


def exercise(work, nova, stream, gcc, clang):
    fixed, none = module(255)
    assert not none
    base = stream.parent.parent / "lib/check"
    assert not check(base, fixed)
    controls = []
    total = 0
    sources = set()
    rival = b"fn conflict() -> usize { return unknown }\r\n"
    for mask in range(256):
        src, offsets = module(mask)
        assert len(offsets) == 8 - mask.bit_count()
        assert changed(src, offsets) == fixed
        assert verify_a3(nova, work / "test.nova", src, offsets) == fixed
        original = check(base, src)
        assert bool(original) == bool(offsets)
        controls.append(("valid", mask, src, original, expected(original, offsets)))
        err = check(base, src + rival)
        assert err and (not offsets or err == original)
        controls.append(("competing", mask, src + rival, err, err))
        total += len(offsets)
        sources.add(src)
    assert len(sources) == 256 and total == 1024
    for cc, kit in (("gcc", gcc), ("clang", clang)):
        verify_build(work / cc, kit, cc, controls)
    print(json.dumps(dict(repaired=sha256(fixed).hexdigest(), bytes=len(fixed), edits=total,
                          proposals=255, unchanged=257), sort_keys=True))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS masks.py NOVA NOVA_STREAM OWNER_GCC OWNER_CLANG")
    with TemporaryDirectory() as temp:
        exercise(Path(temp), *(Path(x).absolute() for x in sys.argv[1:]))
