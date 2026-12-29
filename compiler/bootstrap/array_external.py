"""B4 C11, caller-owned stacks and effects visible to the caller after SIGABRT."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import re
import resource
import signal
from struct import Struct, pack
import subprocess as sp
import sys
import tempfile
from typing import NamedTuple

# Run as a standalone adapter. The external model needs llvm01/verify.py,
# not the bootstrap module of the same name. No LLVM object is built.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "versus_c/llvm01"))
import external_check as external
from verify import cc_flags

EFFECT = """fn effect(y:&mut Array<usize>, d:usize)->usize {
    y[0]=y[0]+1
    return y[0]/d
}
fn probe(x:&mut Array<usize>, y:&mut Array<usize>, op:usize, d:usize)->usize {
    if op==0 {
        x.remove(effect(&mut y,d))
    } else {
        x.truncate(effect(&mut y,d))
    }
    return x.len
}
"""
TOP = 2**64 - 1
SLOT = Struct("=24Q")
# (length of y, initial cell, divisor). An empty y still has valid backing.
SAMPLES = (
    (0, TOP, 0), (1, TOP, 0), (1, 0, 0),
    (1, 0, 3), (1, 0, 1), (1, 1, 1),
    (1, 2, 1), (1, 3, 1), (1, TOP - 1, 1),
)


def emit(tmp, args, text, first):
    p = sp.run(["bash", args.kit / "c11.sh", "--diagnostics=json"],
               input=text.encode(), capture_output=True, timeout=30)
    assert (p.returncode, p.stderr) == (0, b"") and p.stdout, (first, p.returncode, p.stderr)
    code = p.stdout.decode()
    header = code[:code.index(f"size_t fn_{first}(")]
    header += "typedef size_t Cell;\ntypedef Array_0_usize A;\n"
    (tmp / "types.h").write_text(header)
    print(first, "C", sha256(p.stdout).hexdigest(), flush=True)
    return code


def compile_object(tmp, args, code):
    obj = tmp / "library.o"
    flags = [f for f in cc_flags(args.cc, args.sanitize) if f != "-no-pie"]
    sp.run([args.cc, "-std=c11", "-O2", "-pedantic-errors", *flags,
            "-x", "c", "-c", "-", "-o", obj], input=code.encode(), check=True, timeout=45)
    if args.sanitize:
        symbols = sp.check_output(["nm", "-u", obj], timeout=10)
        for marker in (b"__asan_report_load", b"__asan_report_store", b"__ubsan_handle_"):
            assert marker in symbols, (marker, symbols)
    return obj


def descriptors(tmp, args):
    text = external.module("usize")
    inputs = list(external.cases("usize", text, 1024))
    counts = Counter(error.decode().strip().split(": ")[-1] if error else "return"
                     for _, (error, *_) in inputs)
    assert counts == {"return": 1672, "index out of range": 422, "covered stack frame": 420,
                      "stack capacity": 282, "remove": 242, "truncate": 90}, counts
    code = emit(tmp, args, text, "compact")
    obj = compile_object(tmp, args, code)
    external.exercise(tmp, "usize", args.cc, obj, inputs, args.sanitize)
    print("descriptors", len(inputs), dict(sorted(counts.items())), flush=True)


class Observation(NamedTuple):
    process: tuple
    length: int
    top: int
    data: tuple
    y: int


def expected(op, mode, ny, y, d):
    length, top, data = 3, 5, (7, 9, 11)

    def fail(site, why):
        error = f"{site}: Nova trap: {why}\n".encode()
        return Observation((-signal.SIGABRT, b"", error), length, top, data, y)

    if not ny:
        return fail("2:10", "index out of range")
    if y == TOP:
        return fail("2:10", "overflow")
    y += 1
    if not d:
        return fail("3:12", "zero divisor")
    k = y // d
    if op == 0:
        site = "7:9"
        if k >= length:
            return fail(site, "remove")
        length -= 1
        data = data[:k] + data[k+1:] + data[-1:]
    else:
        site = "9:9"
        if k > length:
            return fail(site, "truncate")
        length = k
    if mode:
        return fail(site, "covered stack frame")
    return Observation((0, f"{length}\n".encode(), b""), length, 2 + length, data, y)


def slot(packet, length, mode):
    fields = SLOT.unpack(packet)
    live, before, cells = fields[:9], fields[9:18], fields[18:]
    base, _, _, _, stack, *_ = before
    assert base and (stack == 0) == (mode == 2)
    assert before == (base, 2 + length, 3 if mode == 1 else 2, 6, stack, 2, 2, length, base + 16)
    assert live == (base, live[1], *before[2:7], live[7], before[8])
    assert (cells[0], cells[1], cells[5]) == (81, 82, 83)
    return live[7], live[1], cells[2:5]


def invoke(exe, state, sample):
    fd = state.fileno()
    os.pwrite(fd, bytes(2 * SLOT.size), 0)
    p = sp.run([exe, str(fd)], input=pack("=5Q", *sample), pass_fds=(fd,),
               capture_output=True, timeout=10)
    process = p.returncode, p.stdout, p.stderr
    assert p.returncode in (0, -signal.SIGABRT), (sample, process)
    _, mode, ny, _, _ = sample
    x_len, top, data = slot(os.pread(fd, SLOT.size, 0), 3, mode)
    y_len, y_top, cells = slot(os.pread(fd, SLOT.size, SLOT.size), ny, 0)
    assert (y_len, y_top, cells[1:]) == (ny, 2 + ny, (9, 11))
    return Observation(process, x_len, top, data, cells[0])


def controls(code):
    # Only the probe body is changed. Each control must differ in the named
    # state, with the same status, stdout and first-trap diagnostic.
    start = code.rindex("size_t fn_probe(")
    prefix, body = code[:start], code[start:]
    changed, n = re.subn(r"\bmemmove\([^;]+;", "(void)0;", body)
    assert n == 1
    yield "shift", prefix + changed, (0,), 0, {"data": (7, 9, 11)}
    resize = r"resize_frame\([^;]+;"
    # Remove one call at a time. Leave the other stack write in this unit
    # so both ASan load and store symbols are still observable under GCC -O2.
    calls = list(re.finditer(resize, body))
    assert len(calls) == 2
    for op, match in enumerate(calls):
        changed = body[:match.start()] + "(void)0;" + body[match.end():]
        yield f"top-{op}", prefix + changed, (op,), 0, {"top": 5}
    changed, n = re.subn(r"(check\([^;]+;)(.*?)(%s)" % resize,
                         r"\1\3\2", body, flags=re.S)
    assert n == 2
    yield "early", prefix + changed, (0, 1), 1, {"length": 3, "data": (7, 9, 11)}
    # (0+1)/3 and (0+2)/3 both yield 0. Only the y cell reveals the extra call.
    changed, n = re.subn(r"(fn_effect\([^;]+\))", r"(\1,\1)", body)
    assert n == 2
    yield "double", prefix + changed, (0, 1), 0, {"y": 2}


def effects(tmp, args, state):
    def build(code):
        obj = compile_object(tmp, args, code)
        exe = tmp / "effects"
        external.build_c(args.cc, "-I", tmp, HERE / "array_external.c", obj, "-o", exe,
                         san=args.sanitize)
        return exe

    code = emit(tmp, args, EFFECT, "effect")
    exe = build(code)
    counts = Counter()
    for op, mode, values in product(range(2), range(3), SAMPLES):
        sample = op, mode, *values
        want = expected(*sample)
        got = invoke(exe, state, sample)
        assert got == want, (sample, got, want)
        counts[got.process[2].decode().strip() or "return"] += 1
    print("effects", counts.total(), dict(sorted(counts.items())), flush=True)
    for name, changed, ops, mode, fields in controls(code):
        exe = build(changed)
        for op in ops:
            sample = op, mode, 1, 0, 3
            want = expected(*sample)
            got = invoke(exe, state, sample)
            assert got != want and got == want._replace(**fields), (name, sample, got, want)
        print("control", name, len(ops), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as state:
        print("B4", args.cc, "ASan+UBSan" if args.sanitize else "ordinary", flush=True)
        descriptors(Path(work), args)
        effects(Path(work), args, state)
