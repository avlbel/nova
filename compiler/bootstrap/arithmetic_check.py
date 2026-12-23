"""Independent expected results and exact first traps for B4 on Linux LP64."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import tempfile

import arithmetic_host
import emit_check
import emit_host
import verify as v

LOW = -(2**31)
HIGH = 2**31 - 1
MAX = 2**64 - 1
BOUNDS = {"i32": (LOW, HIGH), "usize": (0, MAX)}
VALUES = {
    "i32": [LOW, LOW + 1, -7, -2, -1, 0, 1, 2, 7, HIGH - 1, HIGH],
    "usize": [0, 1, 2, 7, 2**32 - 1, 2**32, MAX - 1, MAX],
}


class Trap(Exception):
    pass


def arithmetic(t, op, x, y, site):
    lo, hi = BOUNDS[t]
    if op in ("/", "%"):
        if not y:
            raise Trap(site, "zero divisor")
        q = abs(x) // abs(y)
        if (x < 0) != (y < 0):
            q = -q
        if not lo <= q <= hi:
            raise Trap(site, "overflow")
        return q if op == "/" else x - q * y
    z = {"+": x + y, "-": x - y, "*": x * y}[op]
    if not lo <= z <= hi:
        raise Trap(site, "overflow")
    return z


def functions():
    """Each @ marks the first token of an expression with a possible trap."""
    for t, values in VALUES.items():
        for i, op in enumerate("+-*/%"):
            yield (
                f"op{t}{i}",
                t,
                t,
                f"@a {op} b",
                product(values, repeat=2),
                lambda p, x, y, t=t, op=op: arithmetic(t, op, x, y, p[0]),
            )
    yield (
        "neg",
        "i32",
        "i32",
        "@-a",
        [(a,) for a in VALUES["i32"]],
        (lambda p, a: arithmetic("i32", "-", 0, a, p[0])),
    )

    def pair(p, a, b, c, d):
        left = arithmetic("i32", "+", a, b, p[1])
        right = arithmetic("i32", "/", c, d, p[2])
        return arithmetic("i32", "*", left, right, p[0])

    yield (
        "pair",
        "i32",
        "i32",
        "@(@a + b) * (@c / d)",
        [
            (HIGH, 1, 2, 0),
            (HIGH, 1, LOW, -1),
            (0, 1, LOW, -1),
            (0, 0, 1, 0),
            (HIGH, 0, 4, 2),
            (-2, 1, -7, 2),
        ],
        pair,
    )
    for op, name in [("&&", "both"), ("||", "either")]:

        def lazy(p, a, b, c, op=op):
            if (a == 0) == (op == "||"):
                return a == 0
            return arithmetic("usize", "/", b, c, p[0]) > 0

        yield (
            name,
            "usize",
            "bool",
            f"a == 0 {op} @b / c > 0",
            product(range(2), repeat=3),
            lazy,
        )

    def fields(p, a, b, c, d):
        y = arithmetic("i32", "/", a, b, p[0])
        x = arithmetic("i32", "+", c, d, p[1])
        return f"{x},{y}"

    yield (
        "fields",
        "i32",
        "Pair",
        "Pair{y:@a / b,x:@c + d}",
        [
            (2, 0, HIGH, 1),
            (LOW, -1, HIGH, 1),
            (0, 1, HIGH, 1),
            (-7, 2, 2, 3),
        ],
        fields,
    )


def suite():
    lines = ["struct Pair{", "x:i32", "y:i32", "}"]
    modules = []
    calls = []
    tests = []
    for name, t, result, expr, inputs, oracle in functions():
        inputs = list(inputs)
        n = len(inputs[0])
        params = ",".join(f"{letter}:{t}" for letter in "abcd"[:n])
        header = f"fn {name}({params})->{result}{{"
        body = "    return " + expr
        sites = []
        while "@" in body:
            sites.append(f"{len(lines) + 2}:{body.index('@') + 1}")
            body = body.replace("@", "", 1)
        module = [header, body, "}"]
        lines.extend(module)
        modules.append("\n".join((lines[:4] if result == "Pair" else []) + module))
        convert = "(int32_t)strtoll" if t == "i32" else "(size_t)strtoull"
        args = ",".join(f"{convert}(argv[{i + 2}],0,10)" for i in range(n))
        call = f"fn_{name}({args})"
        if result == "Pair":
            action = f'S_Pair p={call}; printf("%d,%d\\n",p.f_x,p.f_y);'
        elif result == "usize":
            action = f'printf("%zu\\n",{call});'
        else:
            action = f'printf("%d\\n",{call});'
        calls.append(
            f'if (argc=={n + 2} && !strcmp(argv[1],"{name}")){{{action}return 0;}}'
        )
        for row in inputs:
            try:
                value = oracle(sites, *row)
                if isinstance(value, bool):
                    value = int(value)
                expected = (0, f"{value}\n".encode(), b"")
            except Trap as err:
                site, why = err.args
                expected = (
                    -signal.SIGABRT,
                    b"",
                    f"{site}: Nova trap: {why}\n".encode(),
                )
            tests.append(([name, *map(str, row)], expected))
    driver = (
        """
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv){
"""
        + "\n".join(calls)
        + "\nreturn 2;}\n"
    )
    return "\n".join(lines), modules, driver, tests


def build(root, cc, code, san):
    flags = v.FLAGS.copy()
    if san:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    exe = root / "probe"
    sp.run(
        [cc, *flags, "-x", "c", "-", "-o", exe],
        input=code.encode(),
        check=True,
        timeout=60,
    )
    return exe


def observe(exe, args):
    p = sp.run([exe, *args], capture_output=True, timeout=10)
    return p.returncode, p.stdout, p.stderr


def controls(root, source, driver, tests):
    # Three changes in a single independently compiled negative control.
    changes = [
        ("(a + b) * (c / d)", "(c / d) * (a + b)", "pair", (HIGH, 1, 2, 0)),
        ("return -a", "return  -a", "neg", (LOW,)),
        ("a == 0 && b / c > 0", "b / c > 0 && a == 0", "both", (1, 1, 0)),
    ]
    for old, new, _, _ in changes:
        assert source.count(old) == 1
        source = source.replace(old, new)
    exe = build(root, "gcc", v.check(source) + driver, False)
    for _, _, name, row in changes:
        args = [name, *map(str, row)]
        expected = next(answer for key, answer in tests if key == args)
        actual = observe(exe, args)
        assert actual != expected and actual[0] == -signal.SIGABRT and not actual[1], (
            args,
            actual,
        )
        if name == "neg":
            assert actual[2].split(b": Nova trap: ")[-1] == b"overflow\n"
        else:
            assert actual[2].endswith(b": Nova trap: zero divisor\n")
        print("control", name, actual[2].decode().strip())


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument(
        "--candidate", type=Path, help="external emit supporting the complete probe"
    )
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    source, modules, driver, tests = suite()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        controls(root, source, driver, tests)
        if args.candidate:
            code = arithmetic_host.PREAMBLE + emit_check.compile_source(
                args.candidate.resolve(), source
            )
            mode = "candidate"
        else:
            code = v.check(source)
            mode = "reference"
            emit_host.cycle(root, "gcc", args.sanitize, True)
            for s in modules + [source]:
                v.check(s)
                emit_check.compile_source(root / "emit", s, False)
            print("emit refusals", len(modules) + 1, flush=True)
        for cc in ("gcc", "clang"):
            exe = build(root, cc, code + driver, args.sanitize)
            digest = sha256(source.encode())
            totals = Counter()
            for key, expected in tests:
                actual = observe(exe, key)
                assert actual == expected, (cc, key, expected, actual)
                totals[
                    actual[2].split(b": Nova trap: ")[-1].strip().decode() or "ok"
                ] += 1
                digest.update(repr((key, actual)).encode())
            print(
                mode,
                cc,
                "san" if args.sanitize else "ordinary",
                len(tests),
                dict(totals),
                digest.hexdigest(),
                flush=True,
            )


if __name__ == "__main__":
    main()
