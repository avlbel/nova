"""Stateful sequences and first-fault controls for one reborrowed root."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from random import Random
import subprocess as sp
import tempfile

import build
from borrow_check import build_c
from ir01 import checked_graphs
from llvm_backend01 import owner
from owner_cases import Case, TOP
from owner_check import execute, reference, trace_memory
from verify import HERE, minimal, NOVA, PYTHON

EXAMPLE = (HERE / "resize.nova").read_text()
PRELUDE = """fn add(a:&mut Array<usize>, v:usize) {
    a.push(v)
}
fn erase(a:&mut Array<usize>, i:usize) {
    a.remove(i)
}
fn shorten(a:&mut Array<usize>, n:usize) {
    a.truncate(n)
}
fn perform(a:&mut Array<usize>, op:usize, arg:usize) -> usize {
    if op==0 {
        add(&mut a,arg)
        return a.len
    }
    if op==1 { erase(&mut a,arg) }
    if op==2 { shorten(&mut a,arg) }
    if op==3 { a.push(a[arg]) }
    return a.len
}
fn checked(a:&mut Array<usize>, i:usize) {
    a.push(a[i]+1)
}
fn divide(a:&mut Array<usize>, i:usize) {
    a.push(3/a[i])
}
fn trim(a:&mut Array<usize>) -> usize {
    a.truncate(0)
    return 17
}
fn extend(a:&mut Array<usize>) -> usize {
    a.push(7)
    return 42
}
fn shrink(a:&mut Array<usize>) -> usize {
    a.remove(0)
    return 12
}
fn fill(a:&mut Array<usize>, n:usize) -> usize {
    while a.len<n {
        a.push(a.len)
        if a.len==32 { return 32 }
    }
    return a.len
}
"""


def make(body):
    return (
        PRELUDE
        + "fn main()->i32{\n    var a=Array<usize>()\n"
        + "".join("    " + line + "\n" for line in body)
        + "    return 0\n}\n"
    )


def site(text, needle, offset=0):
    assert text.count(needle) == 1, needle
    index = text.index(needle) + offset
    return (
        f"{text.count(chr(10), 0, index) + 1}:{index - text.rfind(chr(10), 0, index)}"
    )


def generated(seed, capacity, steps=32):
    rng = Random(seed)
    xs = []
    body = []
    for step in range(steps):
        options = [0, 0, 0] if len(xs) < capacity else []
        if xs:
            options.extend([1, 1, 2, 4])
            if len(xs) < capacity:
                options.append(3)
        op = rng.choice(options)
        if op == 0:
            arg = rng.choice([0, 1, 255, 256, TOP, rng.getrandbits(64)])
            xs.append(arg)
        elif op == 1:
            arg = rng.randrange(len(xs))
            xs.pop(arg)
        elif op == 2:
            arg = rng.randrange(len(xs) + 1)
            del xs[arg:]
        elif op == 3:
            arg = rng.randrange(len(xs))
            xs.append(xs[arg])
        else:
            i = rng.randrange(len(xs))
            xs[i] = rng.getrandbits(64)
            body.append(f"a[{i}]={xs[i]}")
        if op != 4:
            if rng.randrange(3) == 0 and op < 3:
                name = ("push", "remove", "truncate")[op]
                body.append(f"a.{name}({arg})")
            else:
                body.append(f"if perform(&mut a,{op},{arg})!={len(xs)} {{return 100}}")
        tests = [f"a.len!={len(xs)}"] + [f"a[{i}]!={x}" for i, x in enumerate(xs)]
        body.append("if " + " || ".join(tests) + f" {{return {step + 1}}}")
    return Case(f"seq-{seed}", make(body), capacity)


def cases(count):
    yield Case("resize", EXAMPLE, 2)
    yield Case("capacity", EXAMPLE, 1, trap=("2:5", "stack capacity"))
    yield Case(
        "reuse",
        make(
            [
                "add(&mut a,7)",
                "shorten(&mut a,0)",
                "add(&mut a,42)",
                "erase(&mut a,0)",
                "a.push(9)",
                "if a[0]!=9 {return 1}",
            ]
        ),
        1,
    )
    yield Case(
        "overlap",
        make(
            [
                "if fill(&mut a,50)!=32 {return 1}",
                "erase(&mut a,0)",
                "erase(&mut a,9)",
                "erase(&mut a,29)",
                "if a.len!=29 || a[0]!=1 || a[9]!=11 || a[28]!=30 {return 2}",
                "shorten(&mut a,0)",
                "if fill(&mut a,30)!=30 || a[29]!=29 {return 3}",
            ]
        ),
        32,
    )
    yield Case("rhs-grow", make(["a[0]=extend(&mut a)", "if a[0]!=42 {return 5}"]), 1)
    yield Case(
        "rhs-shift",
        make(
            [
                "a.push(1)",
                "a.push(2)",
                "a[0]=shrink(&mut a)",
                "if a.len!=1 || a[0]!=12 {return 1}",
            ]
        ),
        2,
    )
    for label, lines, where, reason, offset in (
        ("empty-remove", ["erase(&mut a,0)"], "a.remove(i)", "remove", 0),
        ("empty-truncate", ["shorten(&mut a,1)"], "a.truncate(n)", "truncate", 0),
        (
            "empty-copy",
            ["perform(&mut a,3,0)"],
            "a.push(a[arg])",
            "index out of range",
            7,
        ),
        ("empty-trim", ["a[0]=trim(&mut a)"], "a[0]=trim", "index out of range", 0),
        (
            "trim-rhs",
            ["a.push(1)", "a[0]=trim(&mut a)"],
            "a[0]=trim",
            "index out of range",
            0,
        ),
        ("erase-rhs", ["a[9]=shrink(&mut a)"], "a.remove(0)", "remove", 0),
        (
            "cap-rhs",
            ["a.push(0)", "a[9]=extend(&mut a)"],
            "a.push(7)",
            "stack capacity",
            0,
        ),
        (
            "read-first",
            ["a.push(1)", "checked(&mut a,1)"],
            "a.push(a[i]+1)",
            "index out of range",
            7,
        ),
        (
            "add-first",
            [f"a.push({TOP})", "checked(&mut a,0)"],
            "a.push(a[i]+1)",
            "overflow",
            7,
        ),
        (
            "zero-first",
            ["a.push(0)", "divide(&mut a,0)"],
            "a.push(3/a[i])",
            "zero divisor",
            7,
        ),
        ("capacity-in-loop", ["fill(&mut a,3)"], "a.push(a.len)", "stack capacity", 0),
        (
            "double",
            ["add(&mut a,1)", "perform(&mut a,0,9)"],
            "a.push(v)",
            "stack capacity",
            0,
        ),
    ):
        text = make(lines)
        yield Case(label, text, 1, trap=(site(text, where, offset), reason))
    for k in range(count):
        yield generated(201341 + k, (1, 2, 4, 8)[k % 4])


def direct(tmp, c, lib, cli):
    os.environ["NOVA_LLVM_LIB"] = lib
    ir = owner.emit(checked_graphs(c.source), capacity=c.capacity, resize=True)
    obj = tmp / "code.o"
    exe = tmp / "direct"
    build.write_object(ir, obj)
    build.link(obj, exe)
    execute(exe, c)
    if c.label in ("resize", "overlap", "rhs-grow"):
        trace_memory(tmp, exe, c)
    if cli:
        src = tmp / "input.nova"
        out = tmp / "cli"
        src.write_text(c.source)
        sp.run(
            [
                PYTHON,
                "-S",
                NOVA,
                "--backend",
                "llvm",
                "--stack-capacity",
                str(c.capacity),
                src,
                "-o",
                out,
            ],
            env=minimal(lib),
            check=True,
            timeout=30,
        )
        assert exe.read_bytes() == out.read_bytes()
        execute(out, c)
    return sha256(exe.read_bytes()).digest()


def instrument(tmp, c):
    src = tmp / "module.ll"
    exe = tmp / "san"
    ir = owner.emit(checked_graphs(c.source), capacity=c.capacity, resize=True)
    src.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
    build_c("clang", "-x", "ir", src, "-o", exe, san=True)
    if c.label == "resize":
        code = (
            sp.check_output(["objdump", "-d", exe], text=True)
            .split("<fn_grow>:", 1)[1]
            .split("\n\n", 1)[0]
        )
        assert "__asan_report_store" in code and "__asan_report_load" in code
    execute(exe, c)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--count", type=int, default=128)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cli", action="store_true")
    group.add_argument("--sanitize", action="store_true")
    p = parser.parse_args()
    if not __debug__ or p.count < 0:
        parser.error("keep assertions, nonnegative count")
    inputs = list(cases(p.count))
    assert len({c.label for c in inputs}) == len(inputs)
    print(
        "programs",
        len(inputs),
        "traps",
        sum(c.trap is not None for c in inputs),
        flush=True,
    )
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        for cc in ("cc", "clang"):
            for c in inputs:
                reference(tmp, c, cc, p.sanitize)
            print(cc, "ok", flush=True)
        if p.sanitize:
            for c in inputs:
                instrument(tmp, c)
            print("IR ASan ok")
        else:
            for lib in p.lib or [os.environ["NOVA_LLVM_LIB"]]:
                hashes = [direct(tmp, c, lib, p.cli) for c in inputs]
                print(
                    Path(lib).name,
                    len(inputs),
                    sha256(b"".join(hashes)).hexdigest(),
                    flush=True,
                )


if __name__ == "__main__":
    main()
