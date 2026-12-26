"""Cross-check ignored call results, including the stores visible after a trap."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import resource
import subprocess as sp
import tempfile

import loan_exec as loan
from subset import Compiler
import verify as v

EFFECT = """struct Cell{n:usize}
fn effect(a:&mut Array<Cell>,d:usize)->usize{
a[0].n=a[0].n+1
return a[0].n/d
}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{
effect(&mut y,x[0].n)
return y[0].n
}"""
ORDER = """struct Cell{n:usize}
fn bump(a:&mut Array<Cell>)->usize{
a[0].n=a[0].n+1
return a[0].n
}
fn take(a:usize,b:usize)->usize{return a/b}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{
take(bump(&mut x),bump(&mut y))
return x[0].n
}"""


def expected(text, nx, ny, x, y):
    def fail(site, why):
        return loan.ABORT, b"", f"{site}: Nova trap: {why}\n".encode(), loan.cells(x, y)

    if text == EFFECT:
        if not nx:
            return fail("7:15", "index out of range")
    else:
        assert text == ORDER
        if not nx:
            return fail("3:8", "index out of range")
        if x == loan.LIMIT:
            return fail("3:8", "overflow")
        x += 1
    if not ny:
        return fail("3:8", "index out of range")
    if y == loan.LIMIT:
        return fail("3:8", "overflow")
    y += 1
    if text == EFFECT and not x:
        return fail("4:8", "zero divisor")
    value = y if text == EFFECT else x
    return 0, f"{value}\n".encode(), b"", loan.cells(x, y)


def compile_pair(root, sources, cc, san):
    flags = [cc, "-std=c11", "-O2", "-pedantic-errors"]
    if san:
        flags += [*v.SAN, "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    exes = []
    for folder, source in zip(("b4", "python"), sources, strict=True):
        (root / folder).mkdir(exist_ok=True)
        exe = loan.compile_one(root / folder, flags, source)
        if san:
            data = exe.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
        exes.append(exe)
    return flags, exes


def audit(root, state, kit, quick):
    for text in (EFFECT, ORDER):
        standard = Compiler(text).build(library=True).encode()
        raw = text.encode()
        generated = sp.check_output(["bash", kit / "c11.sh", "--diagnostics=json"], input=raw, timeout=30)
        print("input", sha256(raw).hexdigest(), sha256(generated).hexdigest(), flush=True)
        for cc, san in product(("gcc", "clang"), (False, True)):
            flags, exes = compile_pair(root, (generated, standard), cc, san)
            if text == EFFECT:
                sample = (1, 1, 0, 7)
                actual = loan.invoke(loan.compile_one(root, flags + ["-DLOSE_WRITE"], generated), state, *sample)
                correct = expected(text, *sample)
                assert actual[:3] == correct[:3] and actual[3] != correct[3]
            counts, digest = Counter(), sha256()
            values = (0, loan.LIMIT) if quick else loan.VALUES
            for sample in product(range(3), range(3), values, values):
                result = expected(text, *sample)
                for exe in exes:
                    actual = loan.invoke(exe, state, *sample)
                    assert actual == result, (exe, sample, actual, result)
                status, out, err, memory = result
                counts[err.decode().strip() or "ok"] += 1
                if status and memory != loan.cells(*sample[2:]):
                    counts["changed"] += 1
                digest.update(out + err + memory)
            print(cc, "san" if san else "normal", dict(sorted(counts.items())), digest.hexdigest(), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--quick", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile(buffering=0) as state:
        audit(Path(work), state, args.kit, args.quick)
