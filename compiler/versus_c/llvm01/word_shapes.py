"""Cross the full set of padding-free 2-, 4- and 8-byte scalar layouts."""

import argparse
import ctypes as C
import os
from pathlib import Path
from random import Random
import struct
import subprocess as sp
import tempfile

import build
from nova01 import Compiler
from versus_c.llvm01 import record_word

Q = C.c_size_t
P = C.c_void_p
FORMATS = {"bool": "?", "i32": "i", "usize": "Q"}


class Stack(C.Structure):
    _fields_ = [("data", P), ("top", Q), ("depth", Q), ("capacity", Q)]


class Array(C.Structure):
    _fields_ = [("stack", P), ("mark", Q), ("level", Q), ("length", Q), ("data", P)]


def shapes(types=(), size=0):
    if size in (2, 4, 8):
        yield types
    for ty, fmt in FORMATS.items():
        width = struct.calcsize("<" + fmt)
        if size % width == 0 and size + width <= 8:
            yield from shapes(types + (ty,), size + width)


def program(types):
    fields = "\n".join(f"f{k}: {ty}" for k, ty in enumerate(types))
    cases = []
    for k, ty in enumerate(types):
        test = f"row.f{k}" + ("" if ty == "bool" else " != 0")
        cases.append(f"(field=={k} && {test})")
    return f"""struct R {{
{fields}
}}
fn work(a:&mut Array<R>,field:usize)->usize {{
    var i:usize=0
    var j:usize=0
    while i<a.len {{
        let row=a[i]
        if {" || ".join(cases)} {{
            a[j]=row
            j=j+1
        }}
        i=i+1
    }}
    a.truncate(j)
    return a.len
}}
"""


def checks(dll, types, *, adjacent=False):
    fn = C.CDLL(str(dll)).fn_work
    fn.argtypes = [C.POINTER(Array), Q]
    fn.restype = Q
    rng = Random(201396)
    fmt = struct.Struct("<" + "".join(FORMATS[t] for t in types))
    align = max(struct.calcsize("<" + FORMATS[t]) for t in types)
    total = 0
    for n in (0, 1, 2, 7, 32, 129, 256):

        def cell(t, k):
            if t == "bool":
                return bool(k)
            if t == "i32":
                return rng.choice([1, -(2**31), 2**31 - 1, -1]) if k else 0
            return rng.choice([1, 2**63, 2**64 - 1]) if k else 0

        # The longest case covers every subset of selected boolean fields.
        rows = [
            tuple(cell(t, (i >> j) & 1) for j, t in enumerate(types)) for i in range(n)
        ]
        rng.shuffle(rows)
        orig = b"".join(fmt.pack(*r) for r in rows)
        for field in range(len(types) + 1):
            if adjacent:
                kept = [
                    a
                    for a, b in zip(rows, rows[1:])
                    if field < len(types) and a[field] != b[field]
                ]
            else:
                kept = [r for r in rows if field < len(types) and r[field]]
            expected = (
                b"".join(fmt.pack(*r) for r in kept) + orig[len(kept) * fmt.size :]
            )
            for delta in sorted({0, align % fmt.size}):
                storage = C.create_string_buffer(32 + len(orig))
                start = 16 + delta
                ptr = C.addressof(storage) + start
                assert ptr % align == 0
                C.memset(C.addressof(storage), 0xA5, len(storage))
                C.memmove(ptr, orig, len(orig))
                stack = Stack(ptr - fmt.size, n + 1, 3, n + 1)
                a = Array(C.addressof(stack), 1, 3, n, ptr)
                actual = fn(C.byref(a), field)
                assert actual == a.length == len(kept) and stack.top == 1 + actual
                assert storage.raw == b"\xa5" * start + expected + b"\xa5" * (
                    32 - start
                )
                total += 1
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    libs = args.lib or [os.environ["NOVA_LLVM_LIB"]]
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        count = total = 0
        for types in shapes():
            text = program(types)
            src = tmp / "code.c"
            src.write_text(Compiler(text, compact=True).build(True))

            def run(cc, path):
                nonlocal count, total
                dll = tmp / f"lib{count}.so"
                sp.run([cc, "-shared", "-fPIC", "-O2", path, "-o", dll], check=True)
                total += checks(dll, types)
                count += 1

            for cc in ("cc", "clang"):
                run(cc, src)
            for mode in record_word.MODES:
                ir = record_word.lower(text, mode)
                if mode in ("word", "combined"):
                    assert ", align " in ir
                for lib in libs:
                    os.environ["NOVA_LLVM_LIB"] = lib
                    obj = tmp / "code.o"
                    build.write_object(ir, obj)
                    run("cc", obj)
        print(len(list(shapes())), "layouts", count, "libraries", total, "calls")


if __name__ == "__main__":
    main()
