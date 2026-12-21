"""Independent word-boundary and first-trap checks for loop controls."""

from pathlib import Path
from random import Random
import signal
import subprocess as sp
import tempfile

from build import target, write_object
from ir01 import optimize
from loops import CHOICES, TOP, lower
from verify import cc_flags

DIVISORS = (3, 5, 7, 9, 127, 2**32 - 1, 2**63 + 1, TOP)
# At x=3 the first sum reaches TOP and the second overflows at the last update.
SOURCE = f"""fn exact(x:usize)->usize {{
    let n = x % 4
    var acc:usize = {TOP - 6}
    var i:usize = 0
    while i < n {{
        i = i + 1
        acc = acc + i
    }}
    return acc
}}
fn over(x:usize)->usize {{
    let n = x % 4
    var acc:usize = {TOP - 5}
    var i:usize = 0
    while i < n {{
        i = i + 1
        acc = acc + i
    }}
    return acc
}}
fn first(x:usize)->bool {{
    return (x - 1 + 1 / x) % 3 == 0
}}
fn second(x:usize)->bool {{
    return (1 / x + (x - 1)) % 5 != 0
}}
fn zero(x:usize)->bool {{
    return x % 0 == 0
}}
"""
FAULTS = (
    "17:15: Nova trap: overflow",
    "22:13: Nova trap: overflow",
    "25:13: Nova trap: zero divisor",
    "28:12: Nova trap: zero divisor",
)


def sources():
    nova = SOURCE
    header = """#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
extern size_t fn_exact(size_t), fn_over(size_t);
extern bool fn_first(size_t), fn_second(size_t), fn_zero(size_t);
"""
    body = """int main(int argc, char **argv) {
    if (argc>1) {
        switch (argv[1][0]) {
        case '0': return (int)fn_over(3);
        case '1': return fn_first(0);
        case '2': return fn_second(0);
        case '3': return fn_zero(0);
        }
    }
    size_t x;
    while (scanf("%zu", &x)==1) {
        printf("%zu", fn_exact(x));
"""
    for j, d in enumerate(DIVISORS):
        op = "!=" if j % 2 else "=="
        nova += f"fn test{j}(x:usize)->bool{{return x % {d} {op} 0}}\n"
        header += f"extern bool fn_test{j}(size_t);\n"
        body += f'        printf(" %d",fn_test{j}(x));\n'
    return nova, header + body + '        puts("");\n    }\n}\n'


def vectors():
    rng = Random(201295)
    xs = [0, 1, 2, 3, TOP - 1, TOP]
    for d in DIVISORS:
        xs.extend(
            x
            for q in (d, d * 2, TOP - TOP % d)
            for x in (q - 1, q, q + 1)
            if 0 <= x <= TOP
        )
    xs.extend(rng.getrandbits(64) for _ in range(4096))
    result = []
    for x in xs:
        value = TOP - 6 + sum(range(x % 4 + 1))
        bits = [int(bool(x % d) == bool(j % 2)) for j, d in enumerate(DIVISORS)]
        result.append(" ".join(map(str, [value, *bits])) + "\n")
    return "".join(f"{x}\n" for x in xs).encode(), "".join(result).encode()


def run(work):
    target()
    text, driver = sources()
    host = work / "host.c"
    host.write_text(driver)
    data, expected = vectors()
    c = work / "check.c"
    c.write_text(optimize(text, compact=True, library=True)[0].build(True))
    exe = work / "test"
    obj = work / "out.o"
    for mode in ("cc", "clang", *CHOICES):
        if mode in CHOICES:
            write_object(lower(text, mode), obj)
            cmd = ["cc", obj]
        else:
            cmd = [mode, *cc_flags(mode, True), c]
        sp.run([*cmd, "-O2", host, "-o", exe], check=True)
        p = sp.run([exe], input=data, capture_output=True, timeout=10)
        assert (p.returncode, p.stdout, p.stderr) == (0, expected, b""), (
            mode,
            p.stderr,
        )
        for k, msg in enumerate(FAULTS):
            p = sp.run([exe, str(k)], capture_output=True, timeout=5)
            assert (p.returncode, p.stdout, p.stderr) == (
                -signal.SIGABRT,
                b"",
                (msg + "\n").encode(),
            ), (mode, k, p)
        print(mode, len(data.splitlines()), "words", len(FAULTS), "traps")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
