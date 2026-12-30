"""Check path counts, resets and first traps against word and a Python model."""
from pathlib import Path
import resource
import signal
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "word"))
import word_edges as previous
from word import emit as word, passing
import route_edges as edges


MAX = 2**64 - 1
# Keep the six paths, including the nested preparations in the last one.
_, PATHS = previous.PROGRAM.split("fn north(")
PATHS, _ = PATHS.split("fn run(")
PROGRAM = """struct R {
    a: usize
    b: usize
    ticks: usize
    last: usize
    visits: usize
    repeats: usize
    offset: usize
}
fn mark(r: R) -> R {
    var y = r
    y.last = 17
    y.b = y.b + 1
    y.ticks = y.ticks + 1
    y.visits = y.visits + 1
    y.offset = y.offset + 1
    return y
}
fn credit(r: R, amount: usize) -> R {
    var y = r
    y.last = amount
    y.b = y.b + amount
    y.ticks = y.ticks + 1
    if amount != 0 {
        y.visits = y.visits + 1
        return y
    }
    y.visits = 0
    return y
}
fn scale(r: R, d: usize) -> R {
    var y = r
    y.a = y.a / d
    y.repeats = y.repeats + 1
    return y
}
fn north(""" + PATHS + """fn seed(a: usize, b: usize, ticks: usize) -> R {
    return R { a: a, b: b, ticks: ticks, last: 99,
               visits: 0, repeats: 0, offset: 18446744073709551614 }
}
fn run(count: usize, a: usize, b: usize, ticks: usize,
       initial: usize, d: usize, e: usize) -> R {
    var state = seed(a, b, ticks)
    var mode = initial
    var i: usize = 0
    while i < count {
        state = step(state, mode, d, e)
        mode = (mode % 6 + 1) % 6
        i = i + 1
    }
    return state
}
"""

# Keep the existing entry probes and check all fields on every successful exit.
DRIVER = edges.DRIVER.replace(
    'printf("%zu %zu %zu %zu\\n", s.f_a, s.f_b, s.f_ticks, s.f_last);',
    'printf("%zu %zu %zu %zu %zu %zu %zu\\n", s.f_a, s.f_b, s.f_ticks, s.f_last, '
    's.f_visits, s.f_repeats, s.f_offset);')


def cases():
    yield from previous.cases()
    yield 2, 99, 0, 0, 0, 1, 1              # One visit followed by a reset.
    yield 3, 99, 0, 0, 0, 1, 1              # Count again after the reset.
    yield 4, 99, 0, 0, 1, 1, 1              # Three increments after a reset.
    yield 4, 99, MAX - 4, MAX - 3, 0, 1, 1  # b, ticks and offset would overflow.
    yield 4, 99, MAX - 5, MAX - 3, 0, 1, 1  # ticks wins over offset.
    yield 4, 99, MAX - 5, MAX - 4, 0, 1, 1  # The second mark overflows offset.
    yield MAX, 0, MAX, MAX, 0, 0, MAX        # Huge bound, immediate failure.
    yield MAX, MAX, 0, 0, 0, 1, 1            # Huge bound, fourth step fails.


def oracle(count, a, b, ticks, mode, d, e):
    visits, repeats, offset = 0, 0, MAX - 1
    last, trace = 99, ""

    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode(), trace.encode()

    for _ in range(count):
        trace += "S"
        if ticks:
            if not a:
                return trap("66:11", "overflow")
            a -= 1
        payload = {0: None, 1: 0, 2: 3, 3: None, 4: 1}.get(mode, MAX)
        if mode != 3:
            trace += "P"
            divisor = e if mode == 4 else d
            if not divisor:
                return trap("33:11", "zero divisor")
            a //= divisor
            repeats += 1
        if mode >= 5:
            if e == MAX:
                return trap("53:38", "overflow")
            trace += "P"
            a //= e + 1
            repeats += 1
        state = f"{a},{b},{ticks},{last}"
        if payload is None:
            trace += f"M({state})"
            last, inc = 17, 1
            add_site, tick_site = "13:11", "14:15"
        else:
            trace += f"C({state},{payload})"
            last, inc = payload, payload
            add_site, tick_site = "22:11", "23:15"
        if b + inc > MAX:
            return trap(add_site, "overflow")
        if ticks == MAX:
            return trap(tick_site, "overflow")
        visits = visits + 1 if inc else 0
        if payload is None:
            if offset == MAX:
                return trap("16:16", "overflow")
            offset += 1
        b, ticks, mode = b + inc, ticks + 1, (mode + 1) % 6
    out = f"{a} {b} {ticks} {last} {visits} {repeats} {offset}\n"
    return 0, out.encode(), b"", trace.encode()


def sources():
    from bound import emit

    c = passing.Compiler(PROGRAM, opt_ranges=True)
    stock = c.build(library=True)
    control, proof = word(PROGRAM, "run")
    code, plan = emit(PROGRAM, "run")
    assert proof["sentinel"] == 2 and len({stock, control, code}) == 3
    assert plan["fields"] == ["visits"]
    for variant in (control, code):
        assert all(body in variant for name, body in c.done.items() if name != "run")
    # Both visits checks survive in public functions only. The nested scale
    # and the nonzero offset still need their private checks, too.
    for site, copies in (("15:16", 1), ("25:20", 1), ("34:17", 2), ("16:16", 2)):
        token = f',"overflow","{site}");'
        assert control.count(token) == 2 and code.count(token) == copies, site
    # Nonliteral returns must keep the previous tagged fallback.
    for operand in ("mode", "r.a", "mode + 1"):
        changed = PROGRAM.replace("credit(scale(r, d), 3)", f"credit(scale(r, d), {operand})")
        tagged, proof = previous.tagged(changed, "run")
        result, fallback = emit(changed, "run")
        assert proof and tagged != control and result == tagged and not fallback
    # No proof for these loops, even though word still applies.
    for before, after in (("i < count", "i <= count"), ("i + 1", "i + 2"),
                          ("i: usize = 0", "i: usize = 1")):
        changed = PROGRAM.replace(before, after)
        old, proof = word(changed, "run")
        result, fallback = emit(changed, "run")
        assert proof and old != control and result == old and not fallback
    return {"stock": stock, "word": control, "bound": code}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    tests = {args: oracle(*args) for args in cases()}
    stops = [err for status, _, err, _ in tests.values() if status]
    stream = b"".join(row[3] for row in tests.values())
    counts = [stream.count(tag) for tag in (b"S", b"P", b"M", b"C")]
    assert (len(tests), len(stops), len(set(stops)), counts) == (49, 36, 8, [75, 60, 24, 37])
    print("mode cc build cases traps traced_step traced_scale traced_mark traced_credit")
    with TemporaryDirectory() as work, patch.object(edges, "DRIVER", DRIVER):
        for name, code in sources().items():
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    for trace in (False, True):
                        edges.check(Path(work), cc, san, name, code, trace, tests)
                    print(name, cc, "ASan+UBSan" if san else "O3", len(tests), len(stops),
                          *counts, flush=True)
