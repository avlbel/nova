"""Cross-ABI resize with shared post-abort stack, descriptor and data."""

import argparse
from hashlib import sha256
import mmap
import os
from pathlib import Path
from random import Random
import signal
from struct import pack, unpack, unpack_from
import subprocess as sp
import tempfile

import build
from borrow_check import build_c
from ir01 import checked_graphs
from llvm_backend01 import external
from nova01 import Compiler, ctype
from owner_cases import TOP
from verify import HERE, minimal, NOVA, PYTHON

PAGE = mmap.PAGESIZE
SAMPLE = (HERE.parents[1] / "examples/v01/compact.nova").read_text()
COMPACT = SAMPLE.split("fn main")[0]
TYPES = ("Item", "usize", "Row")


def module(kind):
    if kind == "Item":
        prefix = COMPACT
        literal = "Item{stock:1,id:-7}"
    else:
        prefix = ""
        if kind == "Row":
            prefix = """struct Row {
    valid:bool
    b:bool
    c:bool
    d:bool
    stock:i32
}
"""
            literal = "Row{valid:true,d:false,c:true,b:false,stock:-7}"
            test = "item.valid"
        else:
            literal = "123456"
            test = "item > 0"
        prefix += (
            COMPACT[COMPACT.index("fn compact") :]
            .replace("Item", kind)
            .replace("item.stock > 0", test)
        )
    return (
        prefix
        + f"""fn add(a:&mut Array<{kind}>) {{
    a.push({literal})
}}
fn work(a:&mut Array<{kind}>, op:usize, i:usize, j:usize)->usize {{
    if op==0 {{
        return compact(&mut a)
    }}
    if op==1 {{ add(&mut a) }}
    if op==2 {{ a.push(a[i]) }}
    if op==3 {{ a.remove(i) }}
    if op==4 {{ a.truncate(i) }}
    if op==5 {{
        a[i]=a[j]
        a.remove(j)
        add(&mut a)
    }}
    if op==6 {{
        a.truncate(j)
        a.push(a[i])
    }}
    if op==7 {{
        let n=compact(&mut a)
        add(&mut a)
        if a.len!=n+1 {{return 100000}}
    }}
    if op==8 {{
        a[i]=a[j]
        a.truncate(i+1)
        a.remove(j)
    }}
    return a.len
}}
"""
    )


def fixed(kind):
    return {
        "Item": pack("ii", -7, 1),
        "usize": pack("Q", 123456),
        "Row": pack("4Bi", 1, 0, 1, 0, -7),
    }[kind]


def keep(kind, value):
    if kind == "Item":
        return unpack("ii", value)[1] > 0
    if kind == "Row":
        return bool(value[0])
    return int.from_bytes(value, "little") != 0


def make_cell(kind, rng, k):
    if kind == "Item":
        return pack(
            "ii", rng.randint(-(2**31), 2**31 - 1), (-1, 1, 0, 2**31 - 1)[k % 4]
        )
    if kind == "Row":
        return pack("4Bi", k % 2, 1, k % 3 == 0, 0, rng.randint(-(2**31), 2**31 - 1))
    return pack("Q", (0, TOP, rng.getrandbits(64), 1)[k % 4])


class Stop(Exception):
    pass


def oracle(kind, text, op, i, j, side, n, mark, capacity, mode, initial, shift=False):
    start = 0 if not side else PAGE - 8 * capacity
    offset = start + mark * 8 + ((-4 if side else 4) if shift else 0)
    buf = bytearray(b"\xa5" * PAGE)
    buf[offset : offset + 8 * n] = initial
    top = mark + n

    def fail(where, why, occurrence=0, skip=0):
        at = -1
        for _ in range(occurrence + 1):
            at = text.index(where, at + 1)
        first = text[: at + skip]
        loc = f"{first.count(chr(10)) + 1}:{len(first) - first.rfind(chr(10))}"
        raise Stop(f"{loc}: Nova trap: {why}\n")

    def resize(k, where, occurrence=0):
        nonlocal top
        if mode:
            fail(where, "covered stack frame", occurrence)
        if mark + k > capacity:
            fail(where, "stack capacity", occurrence)
        top = mark + k

    def get(k):
        a = offset + 8 * k
        return bytes(buf[a : a + 8])

    def put(k, x):
        a = offset + 8 * k
        buf[a : a + 8] = x

    def compact():
        nonlocal n
        selected = [x for k in range(n) if keep(kind, x := get(k))]
        for k, x in enumerate(selected):
            put(k, x)
        n = len(selected)
        resize(n, "items.truncate(write)")

    def push(x, where, occurrence=0):
        nonlocal n
        resize(n + 1, where, occurrence)
        put(n, x)
        n += 1

    def remove(k, where, occurrence=0):
        nonlocal n
        if k >= n:
            fail(where, "remove", occurrence)
        n -= 1
        for pos in range(k, n):
            put(pos, get(pos + 1))
        resize(n, where, occurrence)

    def truncate(k, where):
        nonlocal n
        if k > n:
            fail(where, "truncate")
        n = k
        resize(n, where)

    try:
        if op in (0, 7):
            compact()
        if op in (5, 8):
            idx = int(op == 8)
            if j >= n:
                fail("a[i]=a[j]", "index out of range", idx, 5)
            if i >= n:
                fail("a[i]=a[j]", "index out of range", idx)
            put(i, get(j))
        if op == 3:
            remove(i, "a.remove(i)")
        if op == 4:
            truncate(i, "a.truncate(i)")
        if op == 5:
            remove(j, "a.remove(j)")
        if op == 6:
            truncate(j, "a.truncate(j)")
        if op == 8:
            truncate(i + 1, "a.truncate(i+1)")
            remove(j, "a.remove(j)", 1)
        if op in (1, 5, 7):
            push(fixed(kind), "a.push(")
        if op in (2, 6):
            idx = int(op == 6)
            if i >= n:
                fail("a.push(a[i])", "index out of range", idx, 7)
            push(get(i), "a.push(a[i])", idx)
        error = None
    except Stop as exc:
        error = str(exc).encode()
    return error, n, top, buf


def cases(kind, text, count, shift=False):
    rng = Random(201371)

    def inputs():
        for op in range(9):
            for mode in range(3):
                for n, mark, space in (
                    (0, 0, 0),
                    (0, 3, 1),
                    (1, 3, 0),
                    (4, 2, 2),
                    (16, 0, 0),
                ):
                    for i, j in ((0, 0), (1, 2), (n, n), (TOP, TOP)):
                        yield op, i, j, n, mark, space, mode
        for _ in range(count):
            n = rng.randrange(1, 129)
            yield (
                rng.randrange(9),
                rng.randrange(n),
                rng.randrange(n + 1),
                n,
                rng.randrange(32),
                rng.randrange(2),
                0,
            )

    for op, i, j, n, mark, space, mode in inputs():
        cap = mark + n + space
        initial = b"".join(make_cell(kind, rng, k) for k in range(n))
        for side in range(2):
            args = op, i, j, side, n, mark, cap, mode
            raw = pack("8Q", *args) + initial
            yield raw, oracle(kind, text, *args, initial, shift)


def check_state(raw, answer, state, data):
    op, i, j, side, n, mark, cap, mode = unpack_from("8Q", raw)
    error, length, top, buf = answer
    fields = unpack("18Q", state)
    before = fields[9:]
    base, _, _, _, stack, *_ = before
    assert (stack == 0) == (mode == 2)
    assert before == (
        base,
        mark + n,
        3 if mode == 1 else 2,
        cap,
        stack,
        mark,
        2,
        n,
        base + 8 * mark,
    )
    expected = list(before)
    expected[1] = top
    expected[7] = length
    assert list(fields[:9]) == expected, (raw[:64], fields[:9], expected)
    assert data == buf, (raw[:64], error, "buffer")


def exercise(tmp, label, cc, obj, inputs, san, shift=False):
    exe = tmp / "probe"
    build_c(
        cc,
        *(["-DSHIFT4"] if shift else []),
        "-I",
        tmp,
        HERE / "external_guard.c",
        obj,
        "-o",
        exe,
        san=san,
    )
    with tempfile.TemporaryFile(dir=tmp) as mem:
        mem.truncate(PAGE * 4)
        fd = mem.fileno()

        def run(raw):
            return sp.run(
                [exe, str(fd)],
                input=raw,
                pass_fds=(fd,),
                capture_output=True,
                timeout=30,
                env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
            )

        ordinary = [(s, a) for s, a in inputs if not a[0]]
        p = run(b"".join(s for s, _ in ordinary))
        assert not p.returncode and not p.stderr, (label, p.returncode, p.stderr[:240])
        stride = PAGE + 8 + 144
        assert len(p.stdout) == stride * len(ordinary)
        for k, (raw, answer) in enumerate(ordinary):
            packet = p.stdout[k * stride : (k + 1) * stride]
            assert unpack_from("Q", packet)[0] == answer[1]
            check_state(raw, answer, packet[8:152], packet[152:])
        for raw, answer in inputs:
            if answer[0]:
                p = run(raw)
                assert (p.returncode, p.stdout, p.stderr) == (
                    -signal.SIGABRT,
                    b"",
                    answer[0],
                ), (
                    label,
                    unpack_from("8Q", raw),
                    p.returncode,
                    p.stderr[:240],
                    answer[0],
                )
                check_state(
                    raw, answer, os.pread(fd, 144, 0), os.pread(fd, PAGE, PAGE * 2)
                )
    print(
        label,
        len(ordinary),
        len(inputs) - len(ordinary),
        sha256(obj.read_bytes()).hexdigest(),
        flush=True,
    )


def live(tmp, cc, obj, san):
    src = tmp / "live.c"
    generated = Compiler(SAMPLE, compact=True).build(False)
    start = generated.index("size_t fn_compact(")
    end = generated.index("int32_t fn_main(")
    src.write_text(
        generated[:start] + "size_t fn_compact(Array_0_Item*);\n" + generated[end:]
    )
    exe = tmp / "live"
    build_c(cc, "-DNOVA_CAP=3", src, obj, "-o", exe, san=san)
    p = sp.run([exe], capture_output=True, timeout=10)
    assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), p.stderr[:320]


def verify(tmp, kind, args):
    text = module(kind)
    shift = args.shift and kind != "usize"
    inputs = list(cases(kind, text, args.count, shift))
    src = tmp / "work.c"
    obj = tmp / "work.o"
    code = Compiler(text, compact=True).build(True)
    src.write_text(code)
    header = code[: code.index("size_t fn_compact(")]
    header += f"typedef {ctype(kind)} Cell;\ntypedef Array_0_{kind} A;\n"
    (tmp / "types.h").write_text(header)

    def check(label, cc):
        exercise(tmp, kind + "-" + label, cc, obj, inputs, args.sanitize, shift)
        if kind == "Item":
            live(tmp, cc, obj, args.sanitize)

    for cc in ("cc", "clang"):
        build_c(cc, "-c", src, "-o", obj, san=args.sanitize)
        check(cc, cc)
    ir = external.emit(checked_graphs(text, library=True))
    if args.cursor:
        from versus_c.llvm01 import cursor

        candidate = cursor.lower(text, args.cursor)
        assert (ir == candidate) == (args.cursor == "llvm")
        ir = candidate
    if args.word:
        from versus_c.llvm01 import record_word

        ir = record_word.lower(text, args.word)
    if args.sanitize:
        path = tmp / "work.ll"
        path.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
        build_c("clang", "-c", "-x", "ir", path, "-o", obj, san=True)
        code = sp.check_output(["nm", "-u", obj], text=True)
        assert "__asan_report_load" in code and "__asan_report_store" in code
        check("IR-ASan", "clang")
        return
    for lib in args.lib or [os.environ["NOVA_LLVM_LIB"]]:
        os.environ["NOVA_LLVM_LIB"] = lib
        build.write_object(ir, obj)
        if args.cli:
            program = tmp / "test.nova"
            program.write_text(text)
            target = tmp / "cli.o"
            sp.run(
                [
                    PYTHON,
                    "-S",
                    NOVA,
                    "--backend",
                    "llvm",
                    "--library",
                    "--object",
                    program,
                    "-o",
                    target,
                ],
                env=minimal(lib),
                check=True,
                timeout=30,
            )
            assert target.read_bytes() == obj.read_bytes()
        for cc in ("cc", "clang"):
            check(Path(lib).name + "-" + cc, cc)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--shift", action="store_true")
    parser.add_argument("--word", choices=("single", "word", "combined"))
    parser.add_argument("--cursor", choices=("llvm", "fields", "bound", "both"))
    parser.add_argument("--count", type=int, default=1024)
    parser.add_argument("--kind", choices=TYPES, action="append")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cli", action="store_true")
    group.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if sum(map(bool, (args.cli, args.cursor, args.word))) > 1:
        parser.error("the isolated controls are not CLI modes")
    if not __debug__ or args.count < 0:
        parser.error("keep assertions, nonnegative count")
    with tempfile.TemporaryDirectory() as work:
        for kind in args.kind or TYPES:
            verify(Path(work), kind, args)


if __name__ == "__main__":
    main()
