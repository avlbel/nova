"""Check early exits and dynamic counts before and after joining three return sites."""
import os
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from join import emit, passing
from forge import CHECK_ENV, FAST, SAN


MAX = 2**64 - 1
PROGRAM = """struct R {
    a: usize
    b: usize
    left: usize
    hits: usize
}
fn bump(r: R) -> R {
    var y = r
    y.a = y.a + 1
    y.left = 0
    return y
}
fn finish(r: R, divisor: usize, delta: usize) -> R {
    var y = r
    y.a = y.a / divisor
    y.b = y.b + delta
    y.hits = y.hits + 1
    return y
}
fn step(r: R, gate: usize, divisor: usize, delta: usize) -> R {
    var y = r
    if y.left != 0 {
        if y.left == 1 {
            y = bump(y)
            return finish(y, divisor, delta)
        }
        y.left = y.left - 1
        if y.left == 1 {
            y.b = y.b - 1
            return finish(y, divisor, delta)
        }
    }
    y.a = y.a / gate
    return finish(y, divisor, delta)
}
fn run(n: usize, a: usize, b: usize, left: usize, hits: usize,
       gate: usize, divisor: usize, delta: usize) -> R {
    var state = R { a: a, b: b, left: left, hits: hits }
    var i: usize = 0
    while i < n {
        state = step(state, gate, divisor, delta)
        i = i + 1
    }
    return state
}
"""

DRIVER = r"""
_Static_assert(sizeof(size_t)==8 && sizeof(unsigned long)==8, "LP64");
int main(int argc, char **argv) {
    if (argc != 9) return 80;
    size_t v[8];
    for (int i = 0; i < 8; ++i) v[i] = strtoul(argv[i+1], 0, 10);
    S_R s = fn_run(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7]);
    printf("%zu %zu %zu %zu\n", s.f_a, s.f_b, s.f_left, s.f_hits);
    return 0;
}
"""


def cases():
    # n, a, b, left, hits, gate, divisor, delta
    yield 0, MAX, MAX, 1, MAX, 0, 0, MAX
    for left in (0, 1, 2, 3, MAX):
        yield 1, 95, 4, left, 7, 3, 2, 9
        yield 1, 95, 4, left, 7, 0, 2, 9
        yield 1, 95, MAX, left, MAX, 0, 0, 1
        yield 1, 95, MAX, left, MAX, 1, 2, 1
        yield 1, 95, 4, left, MAX, 1, 2, 9
    # Follow the second early exit, then the first, then the final return.
    for n in (1, 2, 3):
        yield n, 91, 1, 2, 0, 0, 2, 7
    yield 5, 95, 4, 4, 0, 2, 1, 2
    yield 1, MAX, 0, 1, MAX, 0, 0, 1
    yield 1, MAX, 0, 2, MAX, 0, 0, 1
    yield 1, MAX - 1, 0, 1, MAX - 1, 0, 1, MAX
    yield 2, MAX, 1, 2, 0, 0, 1, 0
    yield 2, 4, 1, 2, MAX - 1, 0, 1, 0
    yield 2, 4, MAX, 2, 0, 0, 1, 1


def oracle(n, a, b, left, hits, gate, divisor, delta):
    trace = b""

    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode(), trace

    for _ in range(n):
        trace += b"s"
        if left == 1:
            trace += b"b"
            if a == MAX:
                return trap("9:11", "overflow")
            a += 1
        elif left == 2:
            if not b:
                return trap("29:19", "overflow")
            b -= 1
        else:
            if not gate:
                return trap("33:11", "zero divisor")
            a //= gate
        left = max(0, left - 1)
        trace += b"f"
        if not divisor:
            return trap("15:11", "zero divisor")
        a //= divisor
        if b + delta > MAX:
            return trap("16:11", "overflow")
        b += delta
        if hits == MAX:
            return trap("17:14", "overflow")
        hits += 1
    return 0, f"{a} {b} {left} {hits}\n".encode(), b"", trace


def marked(code, private):
    # Trace the entered functions, including calls that abort before updating hits.
    head = re.compile(r"^(S_R fn_|static void slot_)(step|bump|finish)\(.*\) \{$", re.M)
    expected = {"S_R fn_"} | ({"static void slot_"} if private else set())
    found = head.findall(code)
    assert sorted(found) == sorted((p, k) for p in expected for k in ("step", "bump", "finish"))

    def insert(match):
        tag = match[2][0]
        if match[1] == "S_R fn_":
            tag = tag.upper()
        return match[0] + f"\nputchar('{tag}'); fflush(stdout);"

    return head.sub(insert, code)


def sources():
    c = passing.Compiler(PROGRAM, opt_ranges=True)
    stock = c.build(library=True)
    base, _ = emit(PROGRAM, "run", fold=False)
    joined, plan = emit(PROGRAM, "run")
    assert base == passing.choose(c, stock, "run")[0] and base != stock
    assert joined != base
    assert (plan["root"], plan["target"], plan["sites"]) == ("step", "finish", 3)
    # Count static sites in the private caller only. Public functions stay intact.
    for code, count in ((base, 3), (joined, 1)):
        assert code.count("\nslot_finish(slot,") == count
        assert code.count("\nslot_bump(slot);") == 1
        assert c.done["step"] in code
    return {"stock": stock, "base": base, "join": joined}


def check(root, cc, san, code, name, trace, tests):
    if trace:
        code = marked(code, name != "stock")
    (root / "test.c").write_text(code + DRIVER)
    flags = list(SAN if san else FAST)
    if san and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, "-std=c11", *flags, "-DNOVA_CAP=16384", "-c", "test.c"], cwd=root, check=True)
    if san:
        symbols = sp.check_output(["nm", "-u", "test.o"], cwd=root)
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        flags.append("-no-pie")
    sp.run([cc, *flags, "test.o", "-o", "run"], cwd=root, check=True)
    for args, (status, out, err, calls) in tests.items():
        if trace:
            out = (calls.upper() if name == "stock" else calls) + out
        proc = sp.run(["./run", *map(str, args)], cwd=root, env=CHECK_ENV,
                      capture_output=True, timeout=10)
        got = proc.returncode, proc.stdout, proc.stderr
        assert got == (status, out, err), (cc, san, name, trace, args, got, status, out, err)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    tests = {args: oracle(*args) for args in cases()}
    stops = [err for status, _, err, _ in tests.values() if status]
    calls = sum(trace.count(b"f") for *_, trace in tests.values())
    assert (len(tests), len(stops), len(set(stops)), calls) == (36, 24, 6, 35)
    print("mode cc build cases traps traced_finish_calls")
    with TemporaryDirectory() as work:
        for name, code in sources().items():
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    for trace in (False, True):
                        check(Path(work), cc, san, code, name, trace, tests)
                    print(name, cc, "ASan+UBSan" if san else "O3", len(tests), len(stops),
                          calls, flush=True)
