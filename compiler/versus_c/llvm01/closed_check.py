"""Shared C11/LLVM, CLI, trace and sanitizer checks for closed programs."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
import tempfile

import build
from borrow_check import build_c
from owner_check import execute, reference, trace_memory
from verify import minimal, NOVA, PYTHON


def direct(tmp, c, lib, cli, lower, trace):
    os.environ["NOVA_LLVM_LIB"] = lib
    ir = lower(c)
    obj = tmp / "code.o"
    exe = tmp / "direct"
    build.write_object(ir, obj)
    build.link(obj, exe)
    execute(exe, c)
    if c.label in trace:
        trace_memory(tmp, exe, c, width=trace[c.label])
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


def instrument(tmp, c, lower, probe):
    src = tmp / "module.ll"
    exe = tmp / "san"
    ir = lower(c)
    src.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
    build_c("clang", "-x", "ir", src, "-o", exe, san=True)
    if c.label == probe[0]:
        code = (
            sp.check_output(["objdump", "-d", exe], text=True)
            .split(f"<fn_{probe[1]}>:", 1)[1]
            .split("\n\n", 1)[0]
        )
        assert "__asan_report_store" in code and "__asan_report_load" in code
    execute(exe, c)


def run(cases, lower, probe, trace, *, check_c=reference):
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
                check_c(tmp, c, cc, p.sanitize)
            print(cc, "ok", flush=True)
        if p.sanitize:
            for c in inputs:
                instrument(tmp, c, lower, probe)
            print("IR ASan ok")
        else:
            for lib in p.lib or [os.environ["NOVA_LLVM_LIB"]]:
                hashes = [direct(tmp, c, lib, p.cli, lower, trace) for c in inputs]
                print(
                    Path(lib).name,
                    len(inputs),
                    sha256(b"".join(hashes)).hexdigest(),
                    flush=True,
                )
