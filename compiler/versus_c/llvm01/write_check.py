"""Cross-ABI writes with post-abort shared memory and two protected edges."""

import argparse
from array import array
from hashlib import sha256
import mmap
import os
from pathlib import Path
from random import Random
import signal
import subprocess as sp
import tempfile

import borrow_check as bc
from verify import DRIVER, HERE, minimal, PYTHON
from versus_c.llvm01.loops import TOP
from versus_c.llvm01.write import lower

MODULE = (HERE / "write.nova").read_text()
LIVE = (HERE / "write_live.nova").read_text()
PAGE = mmap.PAGESIZE


def oracle(op, i, j, xs):
    def fail(site, reason):
        raise bc.Trap(f"{site}: Nova trap: {reason}\n")

    def get(k, site):
        if k >= len(xs):
            fail(site, "index out of range")
        return xs[k]

    def put(k, x, site):
        get(k, site)
        xs[k] = x

    def word(v, site):
        if v > TOP:
            fail(site, "overflow")
        return v

    def bump():
        xs[0] = word(get(0, "2:12") + 1, "2:12")
        return xs[0]

    if op == 0:
        return bump()
    if op == 1:
        x = word(get(j, "11:12") + 1, "11:12")
        put(i, x, "11:5")
        return x
    if op == 2:
        x = word(bump() + i, "16:15")
        put(xs[0], x, "16:5")
        return xs[0]
    if op == 3:
        put(i, bump(), "21:5")
        return bump()
    if op == 4:
        put(i, j, "26:5")
        if not j:
            fail("27:15", "zero divisor")
        put(j, 1, "27:5")
        return xs[i]
    if op == 5:
        if i < len(xs) and xs[i] % 11 == 0:
            xs[i] = get(j, "33:16")
        return len(xs)
    if op == 6:
        for k, x in enumerate(xs):
            if x == 42:
                return k + 1
            if x:
                xs[k] = word(x + 1, "45:16")
        return len(xs)
    assert op == 7
    value = word(get(j, "51:16") + 1, "51:16")
    put(word(i + 1, "51:7"), value, "51:5")
    return len(xs)


def samples():
    for xs in (
        [],
        [0],
        [TOP],
        [0, 9],
        [TOP - 1, 0],
        [1, 2, 3, 4],
        [0, 11, 0, 42, TOP],
        [11, 1, TOP, 0, 2],
        [0, 1, 2, TOP],
        list(range(512)),
    ):
        for op in range(8):
            for i, j in (
                [(0, 0)]
                if op in (0, 6)
                else [
                    (0, 0),
                    (0, 1),
                    (1, 0),
                    (TOP, 0),
                    (TOP, TOP),
                    (len(xs), 0),
                    (0, TOP),
                ]
            ):
                yield op, i, j, xs
    rng = Random(201317)
    for _ in range(1024):
        n = rng.randrange(2, 129)
        xs = [rng.getrandbits(64) for _ in range(n)]
        xs[0] = rng.randrange(n - 1)
        op = rng.randrange(8)
        i = rng.randrange(n - 1)
        j = rng.randrange(1, n)
        if op == 5:
            xs[i] = 11
        yield op, i, j, xs


def vectors():
    ordinary, errors = [], []
    for op, i, j, words in samples():
        xs = words.copy()
        try:
            result = oracle(op, i, j, xs)
            error = None
        except bc.Trap as exc:
            result = None
            error = str(exc).encode()
        for side in range(2 if xs else 3):
            data = array("Q", xs).tobytes()
            expected = (
                data.ljust(PAGE, b"\xa5") if side != 1 else data.rjust(PAGE, b"\xa5")
            )
            raw = (
                " ".join(map(str, [op, i, j, side, len(xs), *words])) + "\n"
            ).encode()
            if error:
                errors.append((raw, error, expected))
            else:
                ordinary.append((raw, array("Q", [result]).tobytes() + expected))
    return ordinary, errors


def exercise(tmp, label, cc, obj, cases, san):
    exe = tmp / "probe"
    bc.build_c(cc, HERE / "write_guard.c", obj, "-o", exe, san=san)
    ordinary, errors = cases
    with tempfile.TemporaryFile(dir=tmp) as mem:
        mem.truncate(PAGE * 4)
        fd = mem.fileno()

        def run(raw):
            return sp.run(
                [exe, str(fd)],
                input=raw,
                pass_fds=(fd,),
                capture_output=True,
                timeout=20,
                env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
            )

        p = run(b"".join(x for x, _ in ordinary))
        assert not p.returncode and not p.stderr, (label, p.returncode, p.stderr[:400])
        assert p.stdout == b"".join(y for _, y in ordinary), label
        for raw, error, expected in errors:
            p = run(raw)
            assert (p.returncode, p.stderr, p.stdout) == (
                -signal.SIGABRT,
                error,
                b"",
            ), (label, raw[:80], p.returncode, p.stderr[:400], error)
            assert os.pread(fd, PAGE, PAGE * 2) == expected, (label, raw[:80], "state")
    print(
        label,
        len(ordinary),
        len(errors),
        sha256(obj.read_bytes()).hexdigest(),
        flush=True,
    )


def owners(tmp, cc, san, obj=None):
    text = bc.optimize(MODULE + LIVE, compact=True, library=False)[0].build(False)
    if obj is not None:
        a = text.index("size_t fn_bump(")
        b = text.index("int32_t fn_main(", a)
        assert text[b:].count("fn_reindex(") == 1
        text = text[:a] + "size_t fn_reindex(Array_0_usize*,size_t);\n" + text[b:]
    src = tmp / "live.c"
    src.write_text(text + bc.ASSERTS)
    exe = tmp / "live"
    for cap, site in ((3, None), (2, "60:5"), (1, "57:5")):
        bc.build_c(
            cc, f"-DNOVA_CAP={cap}", src, *([obj] if obj else []), "-o", exe, san=san
        )
        why = f"{site}: Nova trap: stack capacity\n".encode() if site else None
        assert not bc.execute(exe, error=why)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--fields", choices=("length", "data", "snapshot"))
    p = parser.parse_args()
    if p.cli and p.fields not in (None, "snapshot"):
        parser.error("only the combined snapshot is a CLI mode")
    if not __debug__ or p.cli and p.sanitize:
        parser.error("keep assertions, separate sanitized runs")
    bc.target()
    cases = vectors()
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        src, obj = tmp / "unit.c", tmp / "unit.o"
        src.write_text(
            bc.optimize(MODULE, compact=True, library=True)[0].build(True) + bc.ASSERTS
        )
        for cc in ("cc", "clang"):
            bc.build_c(cc, "-fPIC", "-c", src, "-o", obj, san=p.sanitize)
            exercise(tmp, cc, cc, obj, cases, p.sanitize)
            owners(tmp, cc, p.sanitize)
        for multi in (False, True):
            if p.fields:
                from versus_c.llvm01 import descriptor

                ir = descriptor.lower(MODULE, p.fields, multiple=multi)
            else:
                ir = lower(MODULE, multiple=multi)
            if p.sanitize:
                bc.instrument(tmp, obj, ir)
                # Clang uses the generic hook with size 8 when the input IR
                # does not attach an explicit alignment to the store.
                symbols = sp.check_output(["nm", "-u", obj], text=True).split()
                assert {"__asan_report_store8", "__asan_report_store_n"}.intersection(
                    symbols
                )
                exercise(tmp, f"IR-ASan-{multi}", "clang", obj, cases, True)
                owners(tmp, "clang", True, obj)
                continue
            for lib in p.lib or [os.environ["NOVA_LLVM_LIB"]]:
                os.environ["NOVA_LLVM_LIB"] = lib
                bc.write_object(ir, obj)
                if p.cli:
                    ref = obj.read_bytes()
                    obj.unlink()
                    sp.run(
                        [
                            PYTHON,
                            "-S",
                            DRIVER,
                            "--write",
                            *(["--fixed-fields"] if p.fields else []),
                            "--library",
                            "--object",
                            *(["--multiple"] if multi else []),
                            HERE / "write.nova",
                            "-o",
                            obj,
                        ],
                        env=minimal(lib),
                        check=True,
                    )
                    assert obj.read_bytes() == ref
                exercise(tmp, f"{Path(lib).name}-{multi}", "cc", obj, cases, False)
                for cc in ("cc", "clang"):
                    owners(tmp, cc, False, obj)
        print("live owners ok")


if __name__ == "__main__":
    main()
