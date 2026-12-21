"""C11 layout, live Nova owners, guarded reads and differential trap order."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from random import Random
import signal
import subprocess as sp
import tempfile

from build import target, write_object
from verify import DRIVER, HERE, PYTHON, cc_flags, minimal
from ir01 import optimize
from versus_c.llvm01.borrow import lower

TOP = 2**64 - 1
MODULE = (HERE / "borrow.nova").read_text()
LIVE = (HERE / "live.nova").read_text()
ASSERTS = '\n#define NOVA_ARRAY_DEFINED\n#include "array_abi.h"\n'


class Trap(Exception):
    pass


def oracle(op, i, d, xs):
    def fail(site, why):
        raise Trap(f"{site}: Nova trap: {why}\n")

    def get(index, site):
        if index >= len(xs):
            fail(site, "index out of range")
        return xs[index]

    def word(v, site):
        if v < 0 or v > TOP:
            fail(site, "overflow")
        return v

    def quotient(x, y, site):
        if not y:
            fail(site, "zero divisor")
        return x // y

    if op == 0:
        return len(xs)
    if op == 1:
        return get(i, "6:12")
    if op in (2, 12):
        line = 10 if op == 2 else 59
        return get(word(len(xs) - 1, f"{line}:15"), f"{line}:12")
    if op == 3:
        return int(i < len(xs) and xs[i] % 11 == 0)
    if op == 4:
        return int(i >= len(xs) or xs[i] != 0)
    if op == 5:
        return get(get(i, "22:15"), "22:12")
    if op == 6:
        return word(get(i, "26:12") + quotient(1, d, "26:20"), "26:12")
    if op == 7:
        return word(quotient(1, d, "30:12") + get(i, "30:20"), "30:12")
    if op == 8:
        return get(quotient(i, d, "34:15"), "34:12")
    if op == 9:
        return word(get(i, "38:12") + get(d, "38:20"), "38:12")
    if op == 10:
        return get(word(i + 1, "42:21"), "6:12")
    assert op == 11
    return word(sum(xs[:i]), "53:17")


def samples():
    rng = Random(201300)
    arrays = [
        [],
        [0],
        [TOP],
        [1, 0],
        [TOP, 1, 0],
        [2, 11, 0, 1],
        [0, 2, TOP, 0, 2, 1],
        list(range(512)),
    ]
    for xs in arrays:
        n = len(xs)
        boundary = sorted({0, 1, max(0, n - 1), n, n + 1, TOP})
        for null in range(1 if n else 2):
            for op in range(13):
                for i in [0] if op in (0, 2, 12) else boundary:
                    for d in boundary if 6 <= op <= 9 else [0]:
                        yield op, i, d, null, xs
    for _ in range(4096):
        n = rng.randrange(1, 97)
        xs = [rng.randrange(n) for _ in range(n)]
        op = rng.randrange(13)
        i = rng.randrange(n)
        if op == 10 and i + 1 == n:
            op = 1
        if op in (1, 2, 3, 4, 8, 10, 12):
            xs = [rng.getrandbits(64) for _ in xs]
        yield op, i, rng.randrange(1, n + 1) if op != 9 else rng.randrange(n), 0, xs


def cases():
    ordinary, answers, faults = [], [], []
    for op, i, d, null, xs in samples():
        raw = (" ".join(map(str, [op, i, d, null, len(xs), *xs])) + "\n").encode()
        try:
            expected = oracle(op, i, d, xs)
        except Trap as e:
            faults.append((raw, str(e).encode()))
        else:
            ordinary.append(raw)
            answers.append(f"{expected}\n".encode())
    return ordinary, b"".join(answers), faults


def execute(exe, raw=b"", error=None):
    p = sp.run(
        [exe],
        input=raw,
        timeout=10,
        capture_output=True,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert (p.returncode, p.stderr) == (
        (-signal.SIGABRT, error) if error else (0, b"")
    ), (exe, raw[:100], p.returncode, p.stderr[:500], error)
    if error:
        assert not p.stdout
    return p.stdout


def build_c(cc, *args, san=False):
    sp.run(
        [cc, "-std=c11", "-O2", "-I", HERE, *cc_flags(cc, san), *args],
        check=True,
        timeout=45,
    )


def owner():
    # Keep the C11 owner exactly as generated. For cross-backend calls,
    # replace the body of its only reader by an external declaration.
    reader = MODULE[MODULE.index("fn observe") :]
    code = optimize(reader + LIVE, library=False, compact=True)[0].build(False)
    a = code.index("size_t fn_observe(")
    b = code.index(" {", a)
    end = code.index("int32_t fn_main(", b)
    assert code[b:end].count("return ") == 1 and code[end:].count("fn_observe(") == 2
    return code + ASSERTS, code[:b] + ";\n" + code[end:] + ASSERTS


def owners(tmp, cc, san, obj=None):
    whole, external = owner()
    src = tmp / "owner.c"
    src.write_text(whole if obj is None else external)
    exe = tmp / "live"
    for cap, why in (
        (4, None),
        (3, b"10:5: Nova trap: stack capacity\n"),
        (1, b"7:5: Nova trap: stack capacity\n"),
    ):
        build_c(
            cc, f"-DNOVA_CAP={cap}", src, *([obj] if obj else []), "-o", exe, san=san
        )
        assert not execute(exe, error=why)


def exercise(tmp, label, cc, obj, vectors, *, san=False, extra=False):
    exe = tmp / "probe"
    flags = ["-DEXTRA_READS", "-I", tmp] if extra else []
    build_c(cc, *flags, HERE / "borrow_guard.c", obj, "-o", exe, san=san)
    ordinary, answers, faults = vectors
    assert execute(exe, b"".join(ordinary)) == answers
    for raw, why in faults:
        execute(exe, raw, why)
    print(
        label,
        len(ordinary),
        len(faults),
        sha256(obj.read_bytes()).hexdigest(),
        flush=True,
    )


def instrument(tmp, obj, ir):
    # Instrument the direct IR in a separate Clang pipeline. Clang does
    # not add this function attribute when reading IR instead of C.
    src = tmp / "instrument.ll"
    src.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
    build_c("clang", "-c", "-x", "ir", src, "-o", obj, san=True)
    symbols = sp.check_output(["nm", "-u", obj], text=True)
    assert "__asan_report_load8" in symbols


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--cli", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.cli and args.sanitize:
        parser.error("keep assertions, separate sanitized runs")
    target()
    vectors = cases()
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        obj = tmp / "unit.o"
        src = tmp / "unit.c"
        src.write_text(
            optimize(MODULE, compact=True, library=True)[0].build(True) + ASSERTS
        )
        for cc in ("cc", "clang"):
            build_c(cc, "-fPIC", "-c", src, "-o", obj, san=args.sanitize)
            exercise(tmp, cc, cc, obj, vectors, san=args.sanitize)
            owners(tmp, cc, args.sanitize)
        for multiple in (False, True):
            ir = lower(MODULE, library=True, multiple=multiple)
            if args.sanitize:
                instrument(tmp, obj, ir)
                exercise(tmp, f"IR-ASan-{multiple}", "clang", obj, vectors, san=True)
                owners(tmp, "clang", True, obj)
                continue
            libs = args.lib or [os.environ["NOVA_LLVM_LIB"]]
            for lib in libs:
                os.environ["NOVA_LLVM_LIB"] = lib
                write_object(ir, obj)
                ref = obj.read_bytes()
                if args.cli:
                    sp.run(
                        [
                            PYTHON,
                            "-S",
                            DRIVER,
                            "--borrow",
                            "--library",
                            "--object",
                            *(["--multiple"] if multiple else []),
                            HERE / "borrow.nova",
                            "-o",
                            obj,
                        ],
                        env=minimal(lib),
                        check=True,
                    )
                else:
                    write_object(ir, obj)
                assert ref == obj.read_bytes()
                exercise(tmp, f"{Path(lib).name}-{multiple}", "cc", obj, vectors)
                for cc in ("cc", "clang"):
                    owners(tmp, cc, False, obj)
        print("live owners ok")


if __name__ == "__main__":
    main()
