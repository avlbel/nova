"""Check each bundle module against a sequential model, including overlapping C views."""
import argparse
from array import array
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
sys.path.insert(0, str(COMPILER))
import ir01
import lower
from syntax01 import Error

MAX = 2**64 - 1
WORDS = (0, 1, 2, MAX)
EDGES = (
    lambda a, b, k: a < k <= b,
    lambda a, b, k: b < k <= a,
    lambda a, b, k: a <= k < b,
    lambda a, b, k: b <= k < a,
    lambda a, b, k: b == k != a,
    lambda a, b, k: a == k != b,
    lambda a, b, k: b > a and k <= b,
    lambda a, b, k: b < a and k >= b,
)
RUNS = (
    lambda b, k: k <= b,
    lambda b, k: k > b,
    lambda b, k: k < b,
    lambda b, k: k >= b,
    lambda b, k: k == b,
    lambda b, k: k != b,
    lambda b, k: 0 < b < k,
    lambda b, k: not (0 < b < k),
)


def model(task, index, xs, m, k, shift, *, reread=False):
    """Write destination i back into the live source at i+shift if in range."""
    data = list(xs)
    result = []
    start = previous = 0
    for i in range(min(len(xs), m)):
        current = data[i]
        if task == "E":
            if reread and i:
                previous = data[i-1]
            value = i+1 if i and EDGES[index](previous, current, k) else 0
            previous = current
        else:
            if not RUNS[index](current, k):
                start = i+1
            value = i+1-start
        result.append(value)
        if shift is not None and 0 <= i+shift < len(xs):
            data[i+shift] = value
    return result


def controls(task, index, text, name):
    conflict = f"fn conflict(a:&mut Array<usize>)->usize {{ return {name}(&a, &mut a, 0) }}"
    try:
        ir01.checked_graphs(text + "\n" + conflict, library=True)
    except Error as error:
        assert error.code == "E_BORROW", error
    else:
        raise AssertionError(f"{name} accepted overlapping loans")

    # Neither a stale snapshot nor a reread is used to call generated C.
    cases = list(product(product(WORDS, repeat=2), WORDS))
    assert any(model(task, index, xs, 2, k, 1) != model(task, index, xs, 2, k, None)
               for xs, k in cases), name
    if task == "E":
        assert any(model(task, index, xs, 2, k, 0) !=
                   model(task, index, xs, 2, k, 0, reread=True)
                   for xs, k in cases), name


def vectors():
    for n in range(4):
        yield from product(product(WORDS, repeat=n), range(5), WORDS)
    rng = Random(201730)
    for n in (4, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 255, 256, 257, 511, 512):
        for k in (0, 1, 2**32, 2**63, MAX-1, MAX):
            words = (0, 1, (k-1) & MAX, k, (k+1) & MAX, MAX)
            xs = [rng.choice((*words, rng.getrandbits(64))) for _ in range(n)]
            for m in (0, 1, n-1, n, n+1):
                yield xs, m, k
    for x, k in product(WORDS, repeat=2):
        yield [x]*512, 512, k


def shifts(n, m):
    yield None  # separate allocations, NULL data for zero length
    if n < 4:
        yield from range(-m-1, n+2)
        return
    used = min(n, m)
    # Boundaries of both full buffers and the two prefixes actually accessed.
    choices = {0, 1, 2, 8, max(0, used-1), used, used+1}
    yield from sorted(choices | {-v for v in choices} | {n, n+1, -m, -m-1})


def packet(task, index):
    buf = array("Q")
    assert buf.itemsize == 8
    count = 0
    for xs, m, k in vectors():
        for shift in shifts(len(xs), m):
            a, b = (0, 0) if shift is None else (1 + max(-shift, 0), 1 + max(shift, 0))
            expected = model(task, index, xs, m, k, shift)
            buf.extend((len(xs), m, k, a, b))
            buf.extend(xs)
            buf.extend(expected)
            count += 1
    return buf.tobytes(), count


def variants(task, name, text):
    original = ir01.optimize(text, compact=True, library=True)[0].build(True)
    yield "ir", original
    modes = ("safe", "carry")
    if task == "E":
        modes += ("peel", "reload")
    for mode in modes:
        unit, decisions = lower.generate(text, mode)
        assert decisions[name]["applied"] and unit != original, (name, mode, decisions)
        yield mode, unit


def check(tmp, cc, sanitize):
    flags = ["-std=c11", "-O3", "-march=native"]
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    programs = json.loads((COMPILER/"trials/bundle/programs.json").read_text())
    unit, exe = tmp/"unit.c", tmp/"probe"
    builds = calls = 0
    for task, prefix in (("E", "edge"), ("R", "run")):
        texts, = programs[task]
        assert len(texts) == 8
        for index, text in enumerate(texts):
            name = prefix + str(index)
            controls(task, index, text, name)
            raw, count = packet(task, index)
            for mode, source in variants(task, name, text):
                unit.write_text(source)
                sp.run([cc, *flags, "-DENTRY=fn_"+name, HERE/"overlap.c", unit, "-o", exe],
                       check=True, timeout=30)
                p = sp.run([exe], input=raw, capture_output=True, timeout=30,
                           env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
                assert (p.returncode, p.stdout, p.stderr) == (0, f"{count}\n".encode(), b""), (
                    name, mode, p.returncode, p.stdout, p.stderr[:2000])
                builds += 1
                calls += count
    print(cc, "sanitize", sanitize, "builds", builds, "calls", calls,
          "E_BORROW", 16, "snapshot controls", 16, "reread controls", 8)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.cc, args.sanitize)
