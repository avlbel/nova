"""Verify an unused return code against the two-field control and a Python oracle."""
from pathlib import Path
import resource
import signal
from tempfile import TemporaryDirectory

from word import emit, passing
from route import emit as tagged
import route_edges as edges


MAX = 2**64 - 1
# Keep the two leaf bodies, the preparer, the root and the C client from
# route_edges. Its entry probes record the actual arguments before a trap.
HEAD, REST = edges.PROGRAM.split("fn north(")
_, TAIL = REST.split("fn step(")
PROGRAM = HEAD + """fn north(r: R, mode: usize, d: usize) -> R {
    if mode == 0 {
        return mark(scale(r, d))
    }
    if mode == 1 {
        return credit(scale(r, d), 0)
    }
    return credit(scale(r, d), 3)
}
fn south(r: R, mode: usize, d: usize, e: usize) -> R {
    if mode == 3 {
        return mark(r)
    }
    if mode == 4 {
        return credit(scale(r, e), 1)
    }
    return credit(scale(scale(r, d), e + 1), 18446744073709551615)
}
fn select_path(r: R, mode: usize, d: usize, e: usize) -> R {
    if mode < 3 {
        return north(r, mode, d)
    }
    return south(r, mode, d, e)
}
fn step(""" + TAIL.replace("% 4", "% 6")


def cases():
    # n, a, b, ticks, initial mode, d, e
    yield 0, 0, MAX, MAX, 5, 0, MAX
    for mode in range(6):
        yield 1, 93, 0, 0, mode, 3, 2
        yield 1, 93, MAX, MAX, mode, 3, 2
        yield 1, 93, 0, MAX, mode, 3, 2
        yield 1, 0, MAX, MAX, mode, 0, MAX
        yield 1, 93, MAX, 0, mode, 0, MAX
    yield 1, 93, MAX, 0, 1, 3, 2      # Zero payload leaves a full counter unchanged.
    yield 1, 93, MAX - 3, 0, 2, 1, 0
    yield 1, 93, MAX, 0, 4, 1, 0
    yield 1, 93, MAX, MAX, 5, 1, MAX  # Late addition fails before the leaf.
    yield 1, 93, 0, 0, MAX, 1, 0
    yield 2, 93, 0, 0, 5, 1, 0
    yield 2, 93, 0, MAX - 1, 3, 0, 1
    yield 2, 1, 0, 0, 1, 2, 1
    yield 5, 1000, 1, 0, 0, 2, 3
    yield 6, 1000, 1, 0, 0, 2, 3


def oracle(n, a, b, ticks, mode, d, e):
    # None denotes an actual call without an argument, independent of the
    # return representation or the sentinel chosen by the compiler.
    last, trace = 99, ""

    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode(), trace.encode()

    for _ in range(n):
        trace += "S"
        if ticks:
            if not a:
                return trap("55:11", "overflow")
            a -= 1
        payload = {0: None, 1: 0, 2: 3, 3: None, 4: 1}.get(mode, MAX)
        if mode != 3:
            trace += "P"
            divisor = e if mode == 4 else d
            if not divisor:
                return trap("23:11", "zero divisor")
            a //= divisor
        if mode >= 5:
            if e == MAX:
                return trap("42:38", "overflow")
            trace += "P"
            a //= e + 1
        state = f"{a},{b},{ticks},{last}"
        if payload is None:
            trace += f"M({state})"
            last, inc = 17, 1
            add_site, tick_site = "10:11", "11:15"
        else:
            trace += f"C({state},{payload})"
            last, inc = payload, payload
            add_site, tick_site = "17:11", "18:15"
        if b + inc > MAX:
            return trap(add_site, "overflow")
        if ticks == MAX:
            return trap(tick_site, "overflow")
        b, ticks, mode = b + inc, ticks + 1, (mode + 1) % 6
    return 0, f"{a} {b} {ticks} {last}\n".encode(), b"", trace.encode()


def sources():
    c = passing.Compiler(PROGRAM, opt_ranges=True)
    stock = c.build(library=True)
    control, proof = tagged(PROGRAM, "run")
    assert proof and emit(PROGRAM, "run", word=False)[0] == control
    code, plan = emit(PROGRAM, "run")
    assert plan["sentinel"] == 2 and len({stock, control, code}) == 3
    for variant in (control, code):
        assert all(body in variant for name, body in c.done.items() if name != "run")
    # A single nonliteral return must preserve the whole two-field variant.
    for operand in ("mode", "r.a", "mode + 1"):
        changed = PROGRAM.replace("credit(scale(r, d), 3)", f"credit(scale(r, d), {operand})")
        previous, proof = tagged(changed, "run")
        result, fallback = emit(changed, "run")
        assert proof and previous != control and result == previous and "sentinel" not in fallback
    return {"stock": stock, "route": control, "word": code}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    tests = {args: oracle(*args) for args in cases()}
    stops = [err for status, _, err, _ in tests.values() if status]
    stream = b"".join(row[3] for row in tests.values())
    counts = [stream.count(tag) for tag in (b"S", b"P", b"M", b"C")]
    assert (len(tests), len(stops), len(set(stops)), counts) == (41, 30, 7, [52, 44, 13, 26])
    print("mode cc build cases traps traced_step traced_scale traced_mark traced_credit")
    with TemporaryDirectory() as work:
        for name, code in sources().items():
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    for trace in (False, True):
                        edges.check(Path(work), cc, san, name, code, trace, tests)
                    print(name, cc, "ASan+UBSan" if san else "O3", len(tests), len(stops),
                          *counts, flush=True)
