"""Function families and a full-state Python oracle for the build study."""

import ctypes as C
from pathlib import Path
from random import Random
import struct
import subprocess as sp


SAMPLE = (Path(__file__).resolve().parents[2] / "examples/v01/compact.nova").read_text()
BASE = SAMPLE.split("fn main")[0].replace("fn compact(", "fn work(")
PRED = "item.stock > 0"
STEP = "write = write + 1"


def sources():
    code = {
        "compact": BASE,
        "flags": BASE.replace(
            "id: i32", "x: bool\n    enabled: bool\n    y: bool\n    z: bool"
        ).replace(PRED, "item.enabled"),
        "interval": BASE.replace(PRED, "item.stock > -10 && item.stock < 20"),
        "adjacent": BASE.replace(
            PRED, "read + 1 < items.len && item.stock != items[read + 1].stock"
        ),
        "refusal": BASE.replace(STEP, STEP + "\n            write = write + 0"),
        "mixed32": BASE
        + "".join(
            f"fn above{i}(v:i32)->bool {{ return v > {i} }}\n" for i in range(31)
        ),
    }
    header, body = BASE.split("fn work", 1)
    for count in (8, 32):
        code["dense" + str(count)] = header + "".join(
            f"fn pick{i}" + body.replace(PRED, f"item.stock > {i}")
            for i in range(count)
        )
    return code


def edit(name, variant):
    assert name in ("compact", "mixed32", "dense32")
    assert variant in (0, 1, None)
    text = sources()[name]
    assert text.count(PRED) == 1
    value = "true" if variant is None else str(variant)
    return text.replace(PRED, f"item.stock > {value}")


def model(name, index, rows):
    if name == "adjacent":
        return [a for a, b in zip(rows, rows[1:]) if a[-1] != b[-1]]
    if name == "flags":
        return [row for row in rows if row[1]]
    if name == "interval":
        return [row for row in rows if -10 < row[-1] < 20]
    return [row for row in rows if row[-1] > index]


def check(tmp, name, obj, *, first_threshold=0, symbol="fn_work"):
    from word_shapes import Array, Stack, Q

    dll = tmp / (obj.stem + ".so")
    sp.run(["cc", "-shared", obj, "-o", dll], check=True)
    lib = C.CDLL(str(dll))
    if name == "mixed32":
        for i in range(31):
            fn = getattr(lib, "fn_above" + str(i))
            fn.argtypes = [C.c_int32]
            fn.restype = C.c_bool
            assert not fn(i) and fn(i + 1)
    rng = Random(201401)
    fmt = struct.Struct("<4?i" if name == "flags" else "<ii")
    values = [-(2**31), -10, -9, 0, 1, 1, 19, 20, 31, 32, 2**31 - 1]
    samples = [
        [],
        [0],
        [1],
        values,
        [1] * 11,
        [rng.randint(-35, 52) for _ in range(257)],
    ]
    tests = 0
    for i in range({"dense8": 8, "dense32": 32}.get(name, 1)):
        fn = getattr(lib, "fn_pick" + str(i) if name.startswith("dense") else symbol)
        fn.argtypes = [C.POINTER(Array)]
        fn.restype = Q
        for seq in samples:
            rows = [
                (False, j % 2 == 0, x < 0, x > 20, x) if name == "flags" else (j, x)
                for j, x in enumerate(seq)
            ]
            kept = model(name, i if i else first_threshold, rows)

            def raw(xs):
                return b"".join(fmt.pack(*r) for r in xs)

            storage = C.create_string_buffer(8 * len(seq) + 32)
            C.memset(C.addressof(storage), 0xA5, len(storage))
            ptr = C.addressof(storage) + 12
            C.memmove(ptr, raw(rows), 8 * len(rows))
            stack = Stack(ptr - 8, len(rows) + 1, 2, len(rows) + 1)
            a = Array(C.addressof(stack), 1, 2, len(rows), ptr)
            assert fn(C.byref(a)) == a.length == len(kept)
            assert (stack.top, stack.depth, stack.capacity, stack.data) == (
                1 + len(kept),
                2,
                1 + len(seq),
                ptr - 8,
            )
            assert (a.data, a.stack, a.mark, a.level) == (ptr, C.addressof(stack), 1, 2)
            assert (
                storage.raw
                == b"\xa5" * 12 + raw(kept + rows[len(kept) :]) + b"\xa5" * 20
            )
            tests += 1
    return tests
