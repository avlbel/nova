"""Check early exits, late arguments and entry into each of two shared leaves."""
import os
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from route import emit, passing
from forge import CHECK_ENV, FAST, SAN


MAX = 2**64 - 1
PROGRAM = """struct R {
    a: usize
    b: usize
    ticks: usize
    last: usize
}
fn mark(r: R) -> R {
    var y = r
    y.last = 17
    y.b = y.b + 1
    y.ticks = y.ticks + 1
    return y
}
fn credit(r: R, amount: usize) -> R {
    var y = r
    y.last = amount
    y.b = y.b + amount
    y.ticks = y.ticks + 1
    return y
}
fn scale(r: R, d: usize) -> R {
    var y = r
    y.a = y.a / d
    return y
}
fn north(r: R, mode: usize, d: usize) -> R {
    if mode == 0 {
        return mark(scale(r, d))
    }
    return credit(scale(r, d), r.a)
}
fn south(r: R, mode: usize, d: usize, e: usize) -> R {
    if mode == 2 {
        return mark(r)
    }
    return credit(scale(r, d), r.a / e)
}
fn select_path(r: R, mode: usize, d: usize, e: usize) -> R {
    if mode < 2 {
        return north(r, mode, d)
    }
    return south(r, mode, d, e)
}
fn step(r: R, mode: usize, d: usize, e: usize) -> R {
    var y = r
    if y.ticks == 0 {
        return select_path(y, mode, d, e)
    }
    y.a = y.a - 1
    return select_path(y, mode, d, e)
}
fn run(n: usize, a: usize, b: usize, ticks: usize,
       initial: usize, d: usize, e: usize) -> R {
    var state = R { a: a, b: b, ticks: ticks, last: 99 }
    var mode = initial
    var i: usize = 0
    while i < n {
        state = step(state, mode, d, e)
        mode = (mode % 4 + 1) % 4
        i = i + 1
    }
    return state
}
"""

DRIVER = r"""
_Static_assert(sizeof(size_t)==8 && sizeof(unsigned long)==8, "LP64");
int main(int argc, char **argv) {
    if (argc != 8) return 80;
    size_t v[7];
    for (int i = 0; i < 7; ++i) v[i] = strtoul(argv[i+1], 0, 10);
    S_R s = fn_run(v[0], v[1], v[2], v[3], v[4], v[5], v[6]);
    printf("%zu %zu %zu %zu\n", s.f_a, s.f_b, s.f_ticks, s.f_last);
    return 0;
}
"""


def cases():
    # n, a, b, ticks, initial mode, first divisor, late divisor
    yield 0, 0, MAX, MAX, 3, 0, 0
    for mode in range(4):
        yield 1, 41, 5, 0, mode, 3, 2
        yield 1, 0, 0, 0, mode, 1, 1
        yield 1, MAX, 0, 0, mode, 2, 1
        yield 1, 41, 5, 0, mode, 0, 0
        yield 1, 41, MAX, MAX, mode, 0, 0
        yield 1, 41, MAX, MAX, mode, 3, 2
        yield 1, 41, 0, MAX, mode, 3, 2
        yield 1, 0, MAX, MAX, mode, 0, 0
        yield 5, 1000, 1, 0, mode, 2, 3
    yield 1, 41, MAX, MAX, 3, 3, 0  # Late division precedes both leaf checks.
    yield 1, 41, MAX, 0, 3, 3, MAX  # A zero payload can be added even at MAX.
    yield 2, 41, 5, 0, 2, 3, 0     # Early mark skips e until the second step.
    yield 2, 41, 5, 0, 2, 0, 0
    yield 2, 41, MAX - 1, 0, 0, 2, 1
    yield 2, 41, 0, MAX - 1, 1, 2, 1
    yield 2, 1, 0, 0, 1, 2, 1


def oracle(n, a, b, ticks, mode, d, e):
    last = 99
    trace = ""

    def trap(place, error):
        return -signal.SIGABRT, b"", f"{place}: Nova trap: {error}\n".encode(), trace.encode()

    for _ in range(n):
        trace += "S"
        if ticks:
            if not a:
                return trap("49:11", "overflow")
            a -= 1
        before = a
        if mode != 2:
            trace += "P"
            if not d:
                return trap("23:11", "zero divisor")
            a //= d
        state = f"{a},{b},{ticks},{last}"
        if mode in (0, 2):
            trace += f"M({state})"
            b += 1
            last = 17
            add_site, tick_site = "10:11", "11:15"
        else:
            if mode != 1 and not e:
                return trap("36:32", "zero divisor")
            # The payload uses the record from before the first argument ran.
            last = before if mode == 1 else before // e
            trace += f"C({state},{last})"
            b += last
            add_site, tick_site = "17:11", "18:15"
        if b > MAX:
            return trap(add_site, "overflow")
        if ticks == MAX:
            return trap(tick_site, "overflow")
        ticks += 1
        mode = (mode + 1) % 4
    return 0, f"{a} {b} {ticks} {last}\n".encode(), b"", trace.encode()


def marked(code, private):
    # Observe entries, never the spelling, encoding or location of the route tag.
    # The source order identifies the two leaves, preparer and transition.
    first, second, prepare, _, _, _, root, _ = re.findall(r"^fn (\w+)\(", PROGRAM, re.M)
    roles = {first: "M", second: "C", prepare: "P", root: "S"}
    head = re.compile(r"^(S_R fn_|static void slot_)(\w+)\(([^()]*)\) \{$", re.M)
    seen = []

    def insert(match):
        prefix, key, params = match.groups()
        if key not in roles:
            return match[0]
        if private != (prefix == "static void slot_"):
            # A private call must never fall back to a public body.
            return match[0] + "\nputchar('!'); fflush(stdout);"
        seen.append(key)
        tag = roles[key]
        if tag in ("S", "P"):
            return match[0] + f"\nputchar('{tag}'); fflush(stdout);"
        names = [arg.split()[-1] for arg in params.split(",")]
        fields = [f"({names[0]}).f_{k}" for k in ("a", "b", "ticks", "last")]
        values = fields + names[1:]
        assert len(values) == (5 if tag == "C" else 4)
        fmt = ",".join(["%zu"] * len(values))
        return match[0] + f'\nprintf("{tag}({fmt})", {", ".join(values)}); fflush(stdout);'

    result = head.sub(insert, code)
    assert sorted(seen) == sorted(roles)
    return result


def sources():
    c = passing.Compiler(PROGRAM, opt_ranges=True)
    stock = c.build(library=True)
    carry, selection = passing.choose(c, stock, "run")
    stats, = selection["run"].values()
    assert (stats["fields"], stats["copies"]) == (1, 1)
    joined, _ = emit(PROGRAM, "run", route=False)
    routed, plan = emit(PROGRAM, "run")
    assert plan and len({stock, carry, joined, routed}) == 4
    for code in (joined, routed):
        assert all(body in code for name, body in c.done.items() if name != "run")
    return {"stock": stock, "join": joined, "route": routed}


def check(root, cc, san, name, code, trace, tests):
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
            out = calls + out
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
    marked_calls = b"".join(row[3] for row in tests.values())
    counts = [marked_calls.count(tag) for tag in (b"M", b"C")]
    assert (len(tests), len(stops), len(set(stops)), counts) == (44, 25, 7, [26, 24])
    print("mode cc build cases traps traced_mark traced_credit")
    with TemporaryDirectory() as work:
        for name, code in sources().items():
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    for trace in (False, True):
                        check(Path(work), cc, san, name, code, trace, tests)
                    print(name, cc, "ASan+UBSan" if san else "O3", len(tests), len(stops),
                          *counts, flush=True)
