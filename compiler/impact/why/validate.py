"""An independent numeric oracle, compiled output, first diagnostic and word size."""

import argparse
from array import array
import os
from pathlib import Path
from random import Random
from shlex import split
import signal
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from impact.why.explain import TraceCompiler, report
from impact.why.measure import rule, FORMS, TASKS

DRIVER = r"""
_Static_assert(sizeof(size_t)*8==WIDTH,"width");
int main(void) {
    size_t x;
    while(fread(&x,sizeof x,1,stdin)==1) {
        size_t y=fn_rule(x);
        if(fwrite(&y,sizeof y,1,stdout)!=1) return 2;
    }
    return ferror(stdin)?3:0;
}
"""


def cases(bits):
    top = (1 << bits) - 1
    for task in TASKS:
        for form in FORMS:

            def oracle(x, task=task, form=form):
                if form == "typed" and x >= 4096:
                    return "1:1", "range int[0..4095]"
                if form == "wide" and x > top - 4096:
                    return "2:8", "overflow"
                high = x if form == "wide" else x % 4096
                return 4096 + (high & (~7 if task == "band" else ~124))

            yield rule(task, form), oracle

    def src(expr):
        return "fn rule(x: usize) -> usize {\nreturn " + expr + "\n}\n"

    yield src("x - 1 + (1 / x)"), lambda x: (x - 1 + 1 // x if x else ("2:8", "overflow"))
    yield src("1 / x + (x - 1)"), lambda x: (x - 1 + 1 // x if x else ("2:8", "zero divisor"))
    yield src("x + 1 + 2"), lambda x: (x + 3 if x <= top - 3 else ("2:8", "overflow"))
    yield (
        src("1 / ((x + 31) % 97)"),
        lambda x: (
            ("2:14", "overflow")
            if x > top - 31
            else ("2:8", "zero divisor")
            if x % 97 == 66
            else int(x % 97 == 67)
        ),
    )
    yield src("x / 7 * 7"), lambda x: x - x % 7
    yield src("x / 0 + (1 / x)"), lambda x: ("2:8", "zero divisor")
    yield src("x * 4 + 2"), lambda x: (4 * x + 2 if x <= (top - 2) // 4 else ("2:8", "overflow"))


def inputs(bits):
    top = (1 << bits) - 1
    rng = Random(191264)
    return (
        list(range(65536))
        + [top - i for i in range(65536)]
        + [rng.getrandbits(bits) for _ in range(65536)]
        + [top // 4, top // 4 + 1]
    )


def verify(bits, cc, runner, sanitize):
    assert sys.byteorder == "little"
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits
    words = inputs(bits)
    totals = dict(programs=0, numeric=0, traps=0, witnesses=0, unknown=0)
    with tempfile.TemporaryDirectory() as d:
        for text, oracle in cases(bits):
            compiler = TraceCompiler(text)
            code = compiler.build(True)
            original = Compiler(text)
            assert original.build(True) == code and original.info == compiler.info
            info = report(compiler, "rule", bits)
            assert info["model"] == "scalar"
            flags = (
                ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
                if sanitize
                else []
            )
            sp.run(
                [*split(cc), "-std=c11", "-O3", *flags, "-x", "c", "-", "-o", "check"],
                cwd=d,
                input=(code + DRIVER.replace("WIDTH", str(bits))).encode(),
                check=True,
                timeout=60,
            )

            def run(xs):
                return sp.run(
                    [*split(runner), "./check"],
                    cwd=d,
                    input=array(kind, xs).tobytes(),
                    capture_output=True,
                    timeout=30,
                    env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
                )

            examples = set()
            for row in info["checks"]:
                if row["evidence"] == "witness":
                    x = row["input"]
                    assert oracle(x) == (row["at"], row["reason"]), (text, row)
                    totals["witnesses"] += 1
                    examples.add(x)
                elif row["evidence"] == "unknown":
                    totals["unknown"] += 1
            ok = array(kind)
            expected = array(kind)
            errors = {}
            for x in words:
                y = oracle(x)
                if isinstance(y, tuple):
                    errors.setdefault(y, []).append(x)
                else:
                    ok.append(x)
                    expected.append(y)
            p = run(ok)
            assert p.returncode == 0 and not p.stderr and p.stdout == expected.tobytes(), text
            for values in errors.values():
                examples.update((values[0], values[-1]))
            if "x + 31" in text:
                # The finite probe set misses the zero denominator at x=66.
                assert info["checks"][1]["evidence"] == "unknown"
                examples.add(66)
            for x in examples:
                p = run([x])
                pos, reason = oracle(x)
                assert p.returncode == -signal.SIGABRT and not p.stdout, (text, x, p.stderr)
                assert p.stderr.splitlines()[0] == f"{pos}: Nova trap: {reason}".encode(), (
                    text,
                    x,
                    p.stderr,
                )
            totals["traps"] += len(examples)
            totals["numeric"] += len(ok)
            totals["programs"] += 1
    print(bits, totals)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--sanitize", action="store_true")
    verify(**vars(p.parse_args()))
