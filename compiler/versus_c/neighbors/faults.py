"""Refuse valid but ineligible Nova loops. Observe partial writes even on SIGABRT."""
import argparse
from array import array
import mmap
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
import ir01
from trials.bundle import cases as bundle

MODES = ("safe", "carry", "peel", "reload")
MAX = 2**64 - 1
PAGE = mmap.PAGESIZE
SLOTS = PAGE // 8
EDGE = bundle.correct("E")[0]
RUN = bundle.correct("R")[0]
STEP = "i = i + 1"


def edit(text, old, new):
    assert text.count(old) == 1, (old, text)
    return text.replace(old, new)


# The last two controls allow RHS and destination faults on the same step.
TRAPS = {
    "run5": bundle.render("R", 5, bundle.draft("R")[5]),
    "edge0": edit(edit(EDGE, bundle.BOUND, "i < xs.len"),
                  "dst[i] = 0", "dst[i] = xs[i + 1]"),
    "run0": edit(edit(RUN, bundle.BOUND, "i < xs.len"),
                 "dst[i] = count", "dst[i] = count + cur"),
}


def controls():
    for name, source in (("edge0", EDGE), ("run0", RUN)):
        for old, new in (
            (bundle.BOUND, "i < xs.len"),
            (bundle.BOUND, "i < dst.len"),
            (bundle.BOUND, "i < xs.len && i < xs.len"),
            ("i < dst.len", "i <= dst.len"),
            (bundle.BOUND, "i < xs.len || i < dst.len"),
            ("i: usize = 0", "i: usize = 1"),
            ("i: usize", "i: int[0..1]"),
            ("limit: usize", "limit: int[0..1]"),
            ("-> usize", "-> int[0..1]"),
            ("let cur =", "let cur: int[0..1] ="),
            (STEP, STEP + "\n        " + STEP),
            (STEP, "i = i + 2"),
            (STEP, "dst.push(cur)\n        " + STEP),
            (STEP, "if cur == 0 { break }\n        " + STEP),
            ("let cur = xs[i]", "let cur = xs[i]\n        if cur == 0 { i = limit }"),
            ("xs[i]", "dst[i]"),
            ("xs[i]", "xs[i + 1]"),
            ("cur >= limit", "cur + 1 >= limit"),
            ("return i", "return limit"),
        ):
            yield name, edit(source, old, new)
    for old, new in (
        ("i > 0 && ", ""),
        ("cur >= limit", "cur >= limit || cur == 0"),
        ("prev: usize", "prev: int[0..1]"),
        ("prev = cur", "prev = limit"),
        ("prev = cur", "prev = cur\n        prev = 0"),
        ("dst[i] = 0", "dst[i + 1] = 0"),
        ("dst[i] = 0", "dst[i] = cur + 1"),
        ("dst[i] = 0", "dst[i] = 0\n            dst[0] = cur"),
    ):
        yield "edge0", edit(EDGE, old, new)
    yield "edge0", edit(EDGE, "cur >= limit", "changed(&mut dst, i)") + """
fn changed(dst:&mut Array<usize>, i:usize) -> bool {
    dst[0] = i
    return i == 0
}
"""
    for old, new in (
        ("count: usize = 0", "count: usize = limit"),
        ("count: usize", "count: int[0..1]"),
        ("count = 0", "count = 1"),
        ("count + 1", "count + 2"),
        ("count + 1", "i + 1"),
        ("count = count + 1", "count = count + 1\n            count = count + 1"),
        ("dst[i]", "dst[0]"),
        ("dst[i] = count", "dst[i] = count / cur"),
    ):
        yield "run0", edit(RUN, old, new)


def check():
    import lower

    # Guard against a pass which refuses everything.
    for name, text in (("edge0", EDGE), ("run0", RUN)):
        for mode in MODES:
            _, decisions = lower.generate(text, mode)
            assert decisions[name]["applied"] is True, (name, mode, decisions)

    def rejected(name, text):
        base = ir01.optimize(text, compact=True, library=True)[0].build(True)
        for mode in MODES:
            unit, decisions = lower.generate(text, mode)
            decision = decisions[name]
            reason = decision.get("reason")
            assert decision["applied"] is False, (mode, text, decision)
            assert isinstance(reason, str) and reason.strip(), (mode, text, decision)
            assert unit == base, (mode, text, decision)
        return base

    cases = list(controls())
    for name, text in cases:
        rejected(name, text)
    units = {name: rejected(name, text) for name, text in TRAPS.items()}
    print("rejected", len(cases) + len(units), "programs in", len(MODES), "modes")
    return units


def oracle(name, xs, ys, k):
    last = -1
    for i, x in enumerate(xs):
        site = "11:9"
        if name == "run5":
            if x == k:
                last = i
            value = i - last
        elif name == "run0":
            if x < k:
                last = i
            value = i - last + x
            if value > MAX:
                return b"11:18: Nova trap: overflow\n"
        elif name == "edge0":
            if i and xs[i-1] < k <= x:
                site, value = "7:13", i + 1
            else:
                if i + 1 == len(xs):
                    return b"9:22: Nova trap: index out of range\n"
                site, value = "9:13", xs[i+1]
        else:
            raise ValueError(name)
        if i >= len(ys):
            return f"{site}: Nova trap: index out of range\n".encode()
        ys[i] = value
    return b""


def vectors():
    # m before, on and after a fault. Include both store sites in edge0.
    for xs in ([], [MAX], [0, 3], [3, 0, MAX], [3, 0, 2, MAX],
               [1, 2, 3, 4], [MAX-1, MAX-1, 0], [1, 0, 2] + [4]*(SLOTS-3)):
        for m in sorted({0, max(0, len(xs)-2), max(0, len(xs)-1),
                         len(xs), min(SLOTS, len(xs)+1)}):
            yield xs, m, 2


def page(words):
    return array("Q", words).tobytes().rjust(PAGE, b"\xa5")


def exercise(tmp, exe, name):
    good = traps = 0
    with tempfile.TemporaryFile(dir=tmp) as mem:
        mem.truncate(7 * PAGE)
        fd = mem.fileno()
        for xs, m, k in vectors():
            key = name, xs[:6], m, k
            ys = [0xCCCCCCCCCCCCCCCC + i for i in range(m)]
            assert os.pwrite(fd, page(xs), 3*PAGE) == PAGE
            assert os.pwrite(fd, page(ys), 5*PAGE) == PAGE
            error = oracle(name, xs, ys, k)
            expected = (-signal.SIGABRT, error, b"") if error else (
                0, b"", array("Q", [len(xs)]).tobytes())
            head = array("Q", [len(xs), m, k]).tobytes()
            p = sp.run([exe, str(fd)], cwd=tmp, pass_fds=(fd,), input=head,
                       capture_output=True, timeout=15,
                       env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
            assert (p.returncode, p.stderr, p.stdout) == expected, (
                key, expected, p.returncode, p.stderr[:500], p.stdout[:80])
            assert os.pread(fd, PAGE, 3*PAGE) == page(xs), (key, "source")
            assert os.pread(fd, PAGE, 5*PAGE) == page(ys), (key, "destination")
            good += not error
            traps += bool(error)
    assert good and traps, (name, good, traps)
    return good, traps


def run(tmp, units, cc, sanitize):
    flags = ["-O3", "-march=native", "-std=c11"]
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    driver = (ROOT / "faults.c").read_text()
    exe = tmp / "probe"
    for name, unit in units.items():
        # check() established byte-for-byte identity across all five paths.
        src = unit + "\n" + driver.replace("fn_CALL", "fn_" + name)
        sp.run([cc, *flags, "-x", "c", "-", "-o", exe], cwd=tmp,
               input=src.encode(), check=True, timeout=45)
        good, traps = exercise(tmp, exe, name)
        print(cc, "sanitize", sanitize, name, "returned", good, "trapped", traps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--static", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    units = check()
    if not args.static:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), units, args.cc, args.sanitize)
