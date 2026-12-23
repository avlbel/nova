"""Repeat all decay correctness tests for the separate conditional selection."""

from argparse import ArgumentParser
from pathlib import Path
import random
import resource
import signal
import struct
import subprocess as sp
import tempfile

import choice
import measure
import validate as v

SEEDS = (231101, 231103)


def inputs():
    yield from measure.tasks()
    src = v.text(div=2, mod=7, initial=0, increment=4).replace(
        "if flag", "if acc%3==0 || flag"
    )
    ref = """#include <stddef.h>
#include <stdbool.h>
size_t ref(size_t p,size_t n,bool f){
    size_t s=0;
    for(size_t i=0;i<n;++i,p/=2) if(p%7) s+=(s%3==0||f)?4:1;
    return s;
}
"""
    expected = bytearray()
    for n in range(6):
        for x in range(8**n):
            for flag in range(2):
                score = 0
                for j in range(n):
                    if (x >> j) % 7:
                        score += 4 if flag or score % 3 == 0 else 1
                expected.append(score)
    yield "dependent", src, ref, bytes(expected)


def check(src, n):
    assert n in (0, 2)
    return choice.checks(src, n // 2)


def tests(root, san, count):
    v.structural()
    for s in v.rejected():
        if "&word" not in s:
            choice.checks(s, 0)
    for (task, _), s in v.matrix.inputs().items():
        choice.checks(s, int(task == "A"))
    plain = v.text()
    for s in [
        plain.replace("else {acc=acc+1}", "else {}"),
        plain.replace("else {acc=acc+1}", "else {acc=acc-1}"),
        plain.replace("acc=acc+7", "let f=flag\nacc=acc+7"),
        plain.replace("acc=acc+7", "if r>1{acc=acc+7}"),
        plain.replace("var word", "var b:usize=0\nvar word").replace(
            "acc=acc+7", "b=b+7"
        ),
    ]:
        # Distinguish a valid bound from a valid pair.
        assert (
            choice.analyze(choice.emit.ir01.checked_graphs(s, library=True)["apply"])
            == {}
        )
        assert choice.emit.c11(s)[2]["apply"]
        choice.checks(s, 0)
    v.traps(root, san, check)
    v.all_a(root, san, check)
    for cond, flag, normal in [
        ("flag && word/0>1", 1, False),
        ("flag || word/0>1", 1, True),
        ("flag && word/0>1", 0, True),
    ]:
        s = v.text(
            after="if word==1 && !flag { acc=acc-1000 }" if not normal else ""
        ).replace("if flag", f"if {cond}")
        first = None
        for exe in v.apps(root, s, 2, san, check):
            p = sp.run([exe, "1", "3", str(flag)], capture_output=True, timeout=10)
            if normal:
                assert (
                    not p.returncode
                    and not p.stderr
                    and int(p.stdout) == (18 if flag else 12)
                )
            else:
                assert (
                    p.returncode == -signal.SIGABRT
                    and not p.stdout
                    and b"zero divisor" in p.stderr
                )
                first = first or p.stderr
                assert p.stderr == first
    s = plain.replace("acc=acc+7", "acc=acc+7\nif acc>=18{acc=acc-2}")
    tests = bytearray()
    expected = bytearray()
    for x in range(256):
        for flag in range(2):
            tests.extend(struct.pack("<3Q", x, 11, flag))
            score = 11
            word = x
            for _ in range(11):
                if word % 5:
                    score += 7 if flag else 1
                    if flag and score >= 18:
                        score -= 2
                word //= 3
            expected.extend(struct.pack("<Q", score))
    v.execute(root, s, 2, tests, expected, san, check)
    print("choice refusals 5 short circuit 3 tail 512", flush=True)
    v.extra(root, random.Random(3019), count, san, check)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--sanitize", action="store_true")
    opt.add_argument("--random", type=int, default=5)
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if args.new or args.match:
        if args.new:
            measure.run(args.new, inputs, SEEDS, choice.analyze, choice.checks, 1)
        measure.audit(args.new or args.match, inputs, SEEDS)
    else:
        with tempfile.TemporaryDirectory() as work:
            tests(Path(work), args.sanitize, args.random)
