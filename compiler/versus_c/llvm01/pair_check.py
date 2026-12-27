"""One fixed input, one fixed output. Check partial writes and both error sites."""

import argparse
from array import array
from hashlib import sha256
import mmap
import os
from pathlib import Path
from random import Random
import signal
import subprocess as sp
import sys
import tempfile

import borrow_check as bc
from verify import HERE, NOVA, PYTHON
from llvm_backend01 import backend

sys.path.insert(0, str(HERE.parent / "zed"))
from batch import lower as pilot, program

PAGE = mmap.PAGESIZE
MAX = 2**64 - 1
MODULE = HERE / "pair.nova"


def oracle(op, i, j, src, dst):
    def fail(site, why):
        raise bc.Trap(f"{site}: Nova trap: {why}\n")

    def index(a, k, site):
        if k >= len(a):
            fail(site, "index out of range")
        return k

    def inc(x, site):
        if x == MAX:
            fail(site, "overflow")
        return x + 1

    if op == 0:
        value = inc(src[index(src, j, "2:14")], "2:14")
        dst[index(dst, i, "2:5")] = value
        return dst[i]
    if op == 1:
        dst[index(dst, i, "13:9")] = j
        if not j:
            fail("14:23", "zero divisor")
        k = src[index(src, j, "14:13")]
        dst[index(dst, k, "14:9")] = 1
        return dst[i]
    if op == 2:
        if i < len(dst) and j < len(src):
            dst[i] = src[j]
        return len(src) + len(dst)
    if op == 3:
        value = inc(src[index(src, j, "22:22")], "22:22")
        dst[index(dst, inc(i, "22:13"), "22:9")] = value
        return len(dst)
    assert op == 4
    for k, x in enumerate(src):
        value = inc(x, "27:18")
        dst[index(dst, k, "27:9")] = value
    return len(src)


def samples():
    for src in ([], [0], [MAX], [2, 0, 1], [1, 2, MAX, 4], list(range(512))):
        for n in (0, 1, 2, 4, 512):
            dst = [MAX - k for k in range(n)]
            for op in range(5):
                indices = [(0, 0)] if op == 4 else [
                    (0, 0), (0, 1), (MAX, 0), (MAX, MAX), (n, 0), (0, len(src))
                ]
                for i, j in indices:
                    for side in range(2 if src else 3):
                        for other in range(2 if dst else 3):
                            yield op, i, j, side, other, src, dst
    rng = Random(201666)
    for _ in range(2048):
        n = rng.randint(1, 128)
        m = rng.randint(2, 129)
        src = [rng.getrandbits(64) for _ in range(n)]
        dst = [rng.getrandbits(64) for _ in range(m)]
        op = rng.randrange(5)
        i, j = rng.randrange(m - 1), rng.randrange(n)
        if op == 1:
            src[j] = rng.randrange(m)
        yield op, i, j, rng.randrange(2), rng.randrange(2), src, dst


def vectors():
    ordinary, errors = [], []
    for op, i, j, left, right, src, dst in samples():
        raw = array("Q", [op, i, j, left, right, len(src), len(dst), *src, *dst]).tobytes()
        after = dst.copy()
        try:
            result = oracle(op, i, j, src, after)
            error = None
        except bc.Trap as exc:
            error = str(exc).encode()
        data = array("Q", after).tobytes()
        page = data.rjust(PAGE, b"\xa5") if right == 1 else data.ljust(PAGE, b"\xa5")
        if error:
            errors.append((raw, error, page))
        else:
            ordinary.append((raw, array("Q", [result]).tobytes() + page))
    return ordinary, errors


def exercise(tmp, obj, cc, label, cases, san):
    exe = tmp / "probe"
    bc.build_c(cc, HERE / "pair_guard.c", obj, "-o", exe, san=san)
    ordinary, errors = cases
    with tempfile.TemporaryFile(dir=tmp) as mem:
        mem.truncate(PAGE * 7)
        fd = mem.fileno()

        def run(raw):
            return sp.run(
                [exe, str(fd)], input=raw, pass_fds=(fd,), capture_output=True,
                timeout=20, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
            )

        p = run(b"".join(x for x, _ in ordinary))
        assert not p.returncode and not p.stderr, (label, p.returncode, p.stderr[:400])
        assert p.stdout == b"".join(y for _, y in ordinary), label
        for raw, error, page in errors:
            p = run(raw)
            assert (p.returncode, p.stderr, p.stdout) == (
                -signal.SIGABRT, error, b""
            ), (label, raw[:56], error, p.returncode, p.stderr[:300])
            assert os.pread(fd, PAGE, 5 * PAGE) == page, (label, raw[:56], error)
    print(label, len(ordinary), len(errors), sha256(obj.read_bytes()).hexdigest(), flush=True)


def check(tmp, libs, san):
    source = MODULE.read_text()
    ir = backend.lower(source, library=True)[0]
    assert ir == pilot(source)
    bill = program("llvm")
    assert backend.lower(bill, library=True)[0] == pilot(bill)
    cases = vectors()
    src, obj = tmp / "unit.c", tmp / "unit.o"
    src.write_text(bc.optimize(source, compact=True, library=True)[0].build(True) + bc.ASSERTS)
    for cc in ("gcc", "clang"):
        bc.build_c(cc, "-fPIC", "-c", src, "-o", obj, san=san)
        exercise(tmp, obj, cc, cc, cases, san)
    if san:
        bc.instrument(tmp, obj, ir)
        symbols = sp.check_output(["nm", "-u", obj], text=True).split()
        assert {"__asan_report_store8", "__asan_report_store_n"}.intersection(symbols)
        exercise(tmp, obj, "clang", "IR-ASan", cases, True)
        return
    invoice = tmp / "invoice.nova"
    invoice.write_text(bill)
    for lib in libs or [os.environ["NOVA_LLVM_LIB"]]:
        os.environ["NOVA_LLVM_LIB"] = lib
        for path in (invoice, MODULE):
            bc.write_object(pilot(path.read_text()), obj)
            reference = obj.read_bytes()
            for flags in ([], ["--llvm-neighbor"]):
                obj.unlink()
                sp.run(
                    [PYTHON, "-S", NOVA, "--backend", "llvm", "--library", "--object",
                     *flags, path, "-o", obj],
                    env=dict(PATH="", LC_ALL="C", NOVA_LLVM_LIB=lib),
                    check=True, timeout=30,
                )
                assert obj.read_bytes() == reference
            print(Path(lib).name, path.name, sha256(reference).hexdigest())
        exercise(tmp, obj, "gcc", Path(lib).name, cases, False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.sanitize and args.lib:
        parser.error("keep assertions, separate sanitized runs")
    bc.target()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.lib, args.sanitize)
