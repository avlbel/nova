"""Cross every adjacent field test with the guarded and insufficient-capacity paths."""

import argparse
from collections import Counter
from itertools import product
from operator import eq, gt, lt, ne
import os
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory

from select_check import HOST, LOW, HIGH, SAN, WIDE, DIV, SUM, command
from select_count import BASE, generate
from tally_time import VARIANTS

DRIVER = HOST.replace("int32_t result", "size_t result").replace("%d", "%zu")
EXPRS = {"==": eq, "!=": ne, "<": lt, ">": gt}


def conditions():
    for a, b, op in product(range(2), range(2), EXPRS):
        names = ("id", "stock")
        yield (
            BASE.replace(
                "current.id != events[pos + 1].id",
                f"current.{names[a]} {op} events[pos + 1].{names[b]}",
            ),
            a,
            b,
            op,
        )


def inputs():
    for length in (0, 1, 2, 4, 7, 8, 9, 13):
        yield [(1, 1)] * length
        yield [(length - i, i) for i in range(length)]
        yield [(i, length - i) for i in range(length)]
        yield [(LOW, HIGH) if i % 2 else (HIGH, LOW) for i in range(length)]


def negative():
    yield WIDE
    yield DIV
    yield SUM
    for old, new in (
        ("total + 1", "total + 2"),
        ("total + 1", "1 + total"),
        ("total + 1", "total + cursor"),
        ("total: usize = 0", "total: usize = 1"),
        ("total + 1", "total + total"),
        ("total = total + 1", "total = total + 1\n        total = total + 1"),
        ("return total", "return changes.len"),
        ("return total", "return pos"),
        ("changes.push(current)", "changes.push(events[pos+1])"),
        ("total + 1", "total + 1 / 1"),
    ):
        assert old in BASE
        yield BASE.replace(old, new)


def trial(src, variant):
    code, trace = generate(src, variant)
    return code, trace["work"]["selection"].get("count_site")


def verify(tmp, emit, variants, sanitize, flags=lambda variant: ()):
    totals = Counter()
    for variant in variants:
        for text in negative():
            code, site = emit(text, variant)
            assert not site and code == generate(text)[0]
            totals["refused"] += 1
        for src, a, b, op in conditions():
            code, site = emit(src, variant)
            assert site == "20:17" and code.count('overflow","20:17"') == 1
            (tmp / "test.c").write_text(code + DRIVER)
            for cc in ("gcc", "clang"):
                args = []
                if sanitize:
                    args = [*SAN, "-no-pie"]
                    if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                        args += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
                command(
                    tmp,
                    cc,
                    "-std=c11",
                    "-O2",
                    *args,
                    *flags(variant),
                    "-DNOVA_CAP=7",
                    "test.c",
                    "-o",
                    "run",
                )
                for i, rows in enumerate(inputs()):
                    n = sum(EXPRS[op](x[a], y[b]) for x, y in zip(rows, rows[1:]))
                    blocked = i == 0
                    p = sp.run(
                        [tmp / "run"] + (["blocked"] if blocked else []),
                        input=b"".join(pack("<ii", *row) for row in rows),
                        capture_output=True,
                        timeout=10,
                    )
                    if blocked or n > 7:
                        error = (
                            "7:5: Nova trap: no free data stack"
                            if blocked
                            else "12:13: Nova trap: stack capacity"
                        )
                        want = (-signal.SIGABRT, b"", (error + "\n").encode())
                        totals["blocked" if blocked else "capacity"] += 1
                    else:
                        want = (0, f"{n}\n".encode(), b"")
                        totals["fast" if len(rows) <= 8 else "fallback"] += 1
                    assert (p.returncode, p.stdout, p.stderr) == want, (
                        cc,
                        variant,
                        a,
                        b,
                        op,
                        rows,
                        p,
                        want,
                    )
    print(dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    with TemporaryDirectory() as work:
        verify(Path(work), trial, VARIANTS, parser.parse_args().sanitize)
