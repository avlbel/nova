"""Run native edge probes on guarded calls at the limit of uint32 arithmetic."""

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
from versus_c.call_range.project import ProjectCompiler
from versus_c.call_range.width import MAX32, NarrowCompiler, WordCompiler

CASES = (
    ("x + 1", MAX32 - 1, True, lambda x: x + 1),
    ("x + 1", MAX32, False, lambda x: x + 1),
    ("x * x / 2", 65535, True, lambda x: x**2 // 2),
    ("x * x / 2", 65536, False, lambda x: x**2 // 2),
    ("4294967295 - x", MAX32, True, lambda x: MAX32 - x),
    ("4294967295 / (x + 1)", MAX32 - 1, True, lambda x: MAX32 // (x + 1)),
    ("4294967295 % (x + 1)", MAX32 - 1, True, lambda x: MAX32 % (x + 1)),
)


def program():
    text = ""
    for i, (expr, high, _, _) in enumerate(CASES):
        text += f"""fn formula{i}(x: usize) -> usize {{
return {expr}
}}
fn gate{i}(x: usize) -> usize {{
    if x <= {high} {{ return formula{i}(x) }}
    return x
}}
"""
    return text


def driver(bits):
    branches = "".join(f"case {i}: value=fn_gate{i}(x); break;\n" for i in range(len(CASES)))
    return f"""
_Static_assert(sizeof(size_t)*8=={bits},"word width");
int main(int argc, char **argv) {{
    if(argc!=2) return 2;
    int id=atoi(argv[1]);
    size_t x,value;
    while(fread(&x,sizeof(x),1,stdin)==1) {{
        switch(id) {{
            {branches}
            default: return 3;
        }}
        if(fwrite(&value,sizeof(value),1,stdout)!=1) return 4;
    }}
    return ferror(stdin) ? 5 : 0;
}}
"""


def execute(exe, bits, runner):
    pack = "I" if bits == 32 else "Q"
    assert array(pack).itemsize * 8 == bits and sys.byteorder == "little"
    top = 2**bits - 1
    rng = Random(191292)
    count = stops = 0
    for i, (_, high, _, expected) in enumerate(CASES):

        def run(xs):
            return sp.run(
                [*split(runner), str(exe), str(i)],
                input=array(pack, xs).tobytes(),
                cwd=exe.parent,
                capture_output=True,
                timeout=30,
                env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
            )

        invalid = None
        if bits == 32 and i in (1, 3):
            invalid = high
            p = run([invalid])
            assert p.returncode == -signal.SIGABRT and not p.stdout
            message = f"{2 + 7 * i}:8: Nova trap: overflow".encode()
            assert p.stderr.splitlines()[0] == message, (i, p.stderr)
            if not runner:
                assert p.stderr == message + b"\n"
            stops += 1
        values = {0, 1, 65535, 65536, high - 1, high, high + 1, MAX32 - 1, MAX32, MAX32 + 1, top}
        values.update(rng.randint(0, high) for _ in range(512))
        xs = sorted(x for x in values if x <= top and x != invalid)
        p = run(xs)
        assert not p.returncode and not p.stderr, (i, p.stderr)
        assert list(array(pack, p.stdout)) == [expected(x) if x <= high else x for x in xs], i
        count += len(xs)
    return count, stops


def validate(cc, bits, runner, sanitize):
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"] if sanitize else []
    )
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "app"
        for cls in (Compiler, ProjectCompiler, WordCompiler, NarrowCompiler):
            c = cls(program())
            code = c.build(True)
            if cls is Compiler:
                plain = c
            else:
                assert c.info == plain.info
                assert len(c.uses) == len(CASES)
                for i in range(len(CASES)):
                    assert c.done[f"formula{i}"] == plain.done[f"formula{i}"]
                if cls in (WordCompiler, NarrowCompiler):
                    assert {u.owner for u, _ in c.inlined} == {
                        f"gate{i}" for i, case in enumerate(CASES) if case[2]
                    }
            sp.run(
                [*split(cc), "-std=c11", "-O3", *flags, "-x", "c", "-", "-o", str(exe)],
                input=(code + driver(bits)).encode(),
                check=True,
                cwd=work,
                timeout=90,
            )
            print(cls.__name__, bits, *execute(exe, bits, runner))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    validate(**vars(args))
