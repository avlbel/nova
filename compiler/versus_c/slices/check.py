"""Cross-width execution against a bit-position oracle independent of Nova C output."""

import argparse
from array import array
import os
from pathlib import Path
from random import Random
from shlex import split
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.slices.lower import Experiment


def formulas(width):
    rng = Random(191258)
    # Start with a low digit, then disjoint runs, possibly extending past bit width.
    for i in range(64):
        low = rng.randint(1, 5)
        terms = [f"x % {2**low}"]
        positions = set(range(low))
        for lo, hi in ((6, 11), (13, 21), (23, width)):
            begin = rng.randrange(lo, hi - 1)
            end = rng.randrange(begin + 1, hi + 1)
            if hi == width and i % 3 == 0:
                term = f"x / {2**begin} * {2**begin}"
                end = width
            else:
                if hi == width and i % 3 == 1:
                    end = width + 3
                term = f"x / {2**begin} % {2 ** (end - begin)} * {2**begin}"
            positions.update(range(begin, min(width, end)))
            terms.append(term)
        offset = rng.randrange(17)
        if offset:
            terms.append(str(offset))
        rng.shuffle(terms)
        yield " + ".join(terms), sum(1 << p for p in positions), offset


def inputs(width, full):
    top = (1 << width) - 1
    rng = Random(191259)
    points = [0, top]
    for i in range(width):
        points.extend((1 << i, top ^ (1 << i), (1 << i) - 1, top - ((1 << i) - 1)))
    for i in range(1 << (16 if full else 8)):
        points.extend((i, top - i, rng.getrandbits(width)))
    return points


def check(width, cc, runner, full, sanitize):
    assert sys.byteorder == "little"
    rows = list(formulas(width))
    kind = "Q" if width == 64 else "I"
    words = array(kind, inputs(width, full))
    assert words.itemsize == width // 8
    source = "".join(
        f"fn p{i}(x: usize) -> usize {{ return {expr} }}\n" for i, (expr, _, _) in enumerate(rows)
    )
    table = ", ".join(f"fn_p{i}" for i in range(len(rows)))
    driver = f"""
_Static_assert(sizeof(size_t)*8=={width}, "target width");
static size_t (*const table[])(size_t)={{{table}}};
int main(void) {{
    size_t x, out[{len(rows)}];
    while (fread(&x,sizeof x,1,stdin)==1) {{
        for (size_t i=0;i<{len(rows)};i++) out[i]=table[i](x);
        if (fwrite(out,sizeof out,1,stdout)!=1) return 2;
    }}
    return ferror(stdin) ? 3 : 0;
}}
"""
    with tempfile.TemporaryDirectory() as d:
        for cls in (Compiler, Experiment):
            c = cls(source)
            program = c.build(True) + driver
            if cls == Experiment:
                # Every prefix from the second projection on is rewritten.
                # A shuffled literal can itself extend an already combined prefix.
                expected_joins = 0
                for expr, _, _ in rows:
                    digits = 0
                    for part in expr.split(" + "):
                        digits += part.startswith("x")
                        expected_joins += digits >= 2
                assert len(c.joins) == expected_joins
            flags = (
                ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
                if sanitize
                else []
            )
            sp.run(
                [*split(cc), "-O3", "-std=c11", *flags, "-x", "c", "-", "-o", "check"],
                cwd=d,
                input=program.encode(),
                timeout=120,
                check=True,
            )
            data = sp.check_output(
                [*split(runner), "./check"],
                input=words.tobytes(),
                cwd=d,
                timeout=120,
                env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
            )
            got = array(kind)
            got.frombytes(data)
            assert len(got) == len(rows) * len(words)
            for i, (_, mask, offset) in enumerate(rows):
                expect = array(kind, ((x & mask) + offset for x in words))
                assert got[i :: len(rows)] == expect, (cls, i)
            print(cls.__name__, width, len(rows), len(words), len(got))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--width", type=int, choices=(32, 64), default=64)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--full", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    check(**vars(p.parse_args()))
