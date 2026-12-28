"""Hand-written C11 alternatives for bundle E. No timing in this module."""
import argparse
from array import array
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ir01
sys.path.insert(0, str(Path(ir01.__file__).resolve().parent / "trials" / "bundle"))
import foreign


MODES = ("c", "c_prev", "c_mask", "c_state")

PREV = """    if (!len) return 0;
    size_t prev = xs[0];
    dst[0] = 0;
    for (size_t i = 1; i < len; ++i) {
        const size_t cur = xs[i];
        dst[i] = PRED ? i+1 : 0;
        prev = cur;
    }"""

MASK = """    if (len) dst[0] = 0;
    for (size_t i = 1; i < len; ++i) {
        const size_t prev = xs[i-1], cur = xs[i];
        const size_t event = (LEFT) & (RIGHT);
        dst[i] = (0 - event) & (i+1);
    }"""

STATE = """    if (!len) return 0;
    int was = FIRST;
    dst[0] = 0;
    for (size_t i = 1; i < len; ++i) {
        const size_t cur = xs[i];
        const int now = RIGHT;
        dst[i] = !was && now ? i+1 : 0;
        was = now;
    }"""


def units(mode):
    if mode not in MODES:
        raise ValueError(mode)
    original = list(foreign.units("E", "c"))
    if mode == "c":
        return original
    result = []
    for i, pred in enumerate(foreign.PREDICATES["E"]):
        left, right = pred.split(" && ")
        if mode == "c_mask":
            body = MASK.replace("LEFT", left).replace("RIGHT", right)
        elif mode == "c_state" and i < 6:
            body = STATE.replace("FIRST", right.replace("cur", "xs[0]")).replace("RIGHT", right)
        else:
            body = PREV.replace("PRED", pred)
        old = foreign.C_BODY["E"].replace("PRED", pred)
        assert original[i].count(old) == 1
        result.append(original[i].replace(old, body))
    return result


def examples():
    import foreign_check
    yield from foreign_check.examples()
    # Cross the same boundaries both before and after the separate first step.
    for k in (1, 128, 2**32, 2**63, 2**64-2):
        pattern = (k-1, k, k+1, k+1, k, k-1, k+1, k-1, k-1, k, k)
        for width in (4, 8, 16, 32, 64, 128, 256, 4094):
            for n in range(width-1, width+3):
                xs = (pattern * (1+n//len(pattern)))[:n]
                for m in range(n-1, min(4096, n+1)+1):
                    yield xs, m, k


def vectors():
    import cases
    import foreign_check

    inputs, expected = array("Q"), array("Q")
    assert inputs.itemsize == 8 and sys.byteorder == "little"
    for count, (xs, m, k) in enumerate(examples(), 1):
        inputs.extend((len(xs), m, k, *xs))
        n = min(len(xs), m)
        packet = []
        for i in range(8):
            packet.extend([n, *cases.expected("E", i, xs, m, k)])
            packet.extend([0xa5a5a5a5a5a5a5a5]*(m-n))
        assert packet == list(foreign_check.model("E", xs, m, k)), count
        expected.extend(packet)
    return count, inputs.tobytes(), expected.tobytes()


def check(cc, san, mode, inputs, expected):
    import foreign_check
    import native

    flags = [cc, "-std=c11", *native.FLAGS]
    if san:
        flags.extend(native.SAN)
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        files = []
        for i, source in enumerate(units(mode)):
            files.append(f"lib{i}.c")
            (folder/files[-1]).write_text(source)
        (folder/"driver.c").write_text(foreign_check.DRIVER)
        sp.run([*flags, "driver.c", *files, "-o", "app"], cwd=folder, check=True)
        p = sp.run(["./app"], cwd=folder, input=inputs, capture_output=True, timeout=60,
                   env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        assert p.returncode == 0 and not p.stderr and p.stdout == expected, (
            cc, san, mode, p.returncode, p.stderr[:500], len(p.stdout), len(expected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="also compile and run GCC and Clang")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions enabled")
    import native
    assert native.source_hash(units("c")) == "ff16d4d309e70f4efc1627ea7afe244db93902ffabbd746852d8760651ec4446"
    count, inputs, expected = vectors()
    print("models", count, "cases", 8*count, "calls", flush=True)
    if args.check:
        for cc in ("gcc", "clang"):
            for san in (False, True):
                for mode in MODES:
                    check(cc, san, mode, inputs, expected)
                    print(cc, "san" if san else "release", mode, 8*count, "calls", flush=True)
