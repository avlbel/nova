"""Exercise two private levels, a shared leaf and the exact first trap on either path."""
from collections import Counter
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

import edges
from prefix import duplicate


PROGRAM = """struct R {
    a: usize
    b: usize
    c: usize
}
fn start(initial: usize) -> R {
    let a: usize = 42 / initial
    return R { a: a, b: initial, c: 0 }
}
fn book(r: R, amount: usize) -> R {
    var y = r
    y.b = y.b + amount
    y.c = y.c + 1
    return y
}
fn route(r: R, divisor: usize, amount: usize) -> R {
    var y = r
    y.a = y.a / divisor
    return book(book(y, amount), y.b)
}
fn relay(r: R, divisor: usize, amount: usize) -> R {
    var y = r
    if amount == 0 {
        y = book(y, 1)
        return route(y, divisor, amount)
    }
    return route(y, divisor, amount)
}
fn scan(initial: usize, count: usize, events: &Array<usize>) -> R {
    var state = start(initial)
    var i: usize = 0
    while i < count {
        let x = events[5 * i]
        let y = events[5 * i + 3]
        state = relay(state, x, y)
        i = i + 1
    }
    return state
}
"""


def cases():
    def group(divisor, amount):
        return divisor, 90, 91, amount, 92

    limit = edges.MAX
    good = group(2, 0) + group(3, 7)
    yield 1, 0, ()
    yield 0, 0, ()
    yield 0, 1, ()
    yield 0, 1, good
    # Nine words suffice even though the guard requires ten.
    for n in range(11):
        yield 1, 2, good[:n]
    yield 1, 1, (0,)  # The second load precedes the division.
    yield limit // 2, 1, group(1, 1)  # Exact upper bound in the outer book.
    for initial, bad in (
        (1, group(0, limit)),       # Division before addition.
        (limit, group(0, 0)),       # Addition before division on the early arm.
        (1, group(1, limit)),       # Overflow in the inner book.
        (limit // 2, group(1, 2)),  # Overflow only when adding the snapshot.
    ):
        yield initial, 1, bad
        yield initial, 2, bad  # Trap before the missing second group.
    yield 1, 2, good[:5] + group(0, 0)
    yield 1, 3, good[:5] + group(0, 0)
    yield 1, limit, good
    yield 1, limit // 5 + 1, group(0, 7)


def oracle(initial, count, words):
    fast = 5 * count <= len(words)
    trace = "F" if fast else "S"

    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode(), trace

    if not initial:
        return trap("7:20", "zero divisor")
    a, b, c = 42 // initial, initial, 0
    for i in range(count):
        j = i * 5
        if j >= len(words):
            return trap("33:17", "index out of range")
        if j + 3 >= len(words):
            return trap("34:17", "index out of range")
        divisor, amount = words[j], words[j + 3]
        trace += "r" if fast else "R"
        if not amount:
            trace += "b"
            b += 1
            c += 1
            if b > edges.MAX:
                return trap("12:11", "overflow")
        trace += "d" if fast else "D"
        if not divisor:
            return trap("18:11", "zero divisor")
        a //= divisor
        # Capture b before the inner call overwrites the active record.
        for value in (amount, b):
            trace += "b"
            b += value
            c += 1
            if b > edges.MAX:
                return trap("12:11", "overflow")
    return 0, f"{a} {b} {c}\n".encode(), b"", trace


def marked(code):
    # Separate diagnostic build. Flush before a possible SIGABRT.
    tags = {"slot_relay": "r", "cold_slot_relay": "R", "slot_route": "d",
            "cold_slot_route": "D", "slot_book": "b"}
    head = re.compile(r"^static void ((?:cold_)?slot_\w+)\(.*\) \{$", re.M)
    assert Counter(head.findall(code)) == Counter(tags.keys())

    def insert(match):
        return match[0] + f"\nputchar('{tags[match[1]]}'); fflush(stdout);"

    return head.sub(insert, edges.marked(code))


def variants():
    stock, _ = edges.emit(PROGRAM, "scan", "stock", guard=False)
    guarded, new, plan = duplicate(PROGRAM, "scan")
    assert plan["selected"] == ["route", "relay"]
    # One shared leaf, one saved word per definition of route.
    assert (plan["lines"], plan["words"]) == (13 + 2 * (12 + 18), 2)
    assert duplicate(PROGRAM, "scan", budget=73, words=2) == (guarded, new, plan)
    assert duplicate(PROGRAM, "scan", budget=72, words=2) is None
    assert duplicate(PROGRAM, "scan", budget=73, words=1) is None
    assert guarded == edges.emit(PROGRAM, "scan", "carry")[0]
    assert new != guarded != stock
    return {"stock": stock, "guarded": guarded, "prefix": new, "trace": marked(new)}


def check(root, sources, cc, san):
    totals = Counter()
    for name, code in sources.items():
        edges.compile_one(root, code, cc, san)
        for sample in cases():
            status, out, err, trace = oracle(*sample)
            if name == "trace":
                out = trace.encode() + out
                totals[trace[0], bool(status)] += 1
            initial, count, words = sample
            args = map(str, (initial, count, *words))
            proc = sp.run([root/"run", *args], cwd=root, env=edges.CHECK_ENV,
                          capture_output=True, timeout=10)
            got = proc.returncode, proc.stdout, proc.stderr
            assert got == (status, out, err), (cc, san, name, sample, got, status, out, err)
    counts = [totals[path, failed] for path in "FS" for failed in (False, True)]
    assert min(counts) > 0
    return counts


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    sources = variants()
    print("cc build fast_ok fast_trap slow_ok slow_trap")
    with TemporaryDirectory() as work:
        for cc in ("gcc", "clang"):
            for san in (False, True):
                counts = check(Path(work), sources, cc, san)
                print(cc, "ASan+UBSan" if san else "O3", *counts, flush=True)
