"""Cross the Nova C11 and LLVM paths for a bounded, single root frame."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import tempfile

import build
from borrow_check import build_c
from owner_cases import cases, Case, EXAMPLE
from verify import DRIVER, minimal, PYTHON
from ir01 import optimize
from versus_c.llvm01.owner import lower


def execute(exe, case, *, limited=False):
    cmd = [exe]
    if limited:
        cmd = ["/usr/bin/prlimit", "--as=67108864", exe]
    p = sp.run(
        cmd,
        capture_output=True,
        timeout=10,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    status = case.result
    stderr = b""
    if case.trap:
        status = -signal.SIGABRT
        site, reason = case.trap
        stderr = f"{site}: Nova trap: {reason}\n".encode()
    assert (p.returncode, p.stdout, p.stderr) == (status, b"", stderr), (
        case.label,
        exe,
        p.returncode,
        p.stdout[:150],
        p.stderr[:320],
        status,
        stderr,
    )


def trace_memory(tmp, exe, case, *, width=8):
    # The allocator and dynamic loader have other mappings. Match the exact
    # size of this frame and check that its own address is released on return.
    path = tmp / "memory"
    result = sp.run(
        ["/usr/bin/strace", "-qq", "-e", "trace=mmap,munmap", "-o", path, exe],
        capture_output=True,
        timeout=15,
    )
    assert (result.returncode, result.stdout, result.stderr) == (case.result, b"", b"")
    size = case.capacity * width
    trace = path.read_text()
    addresses = re.findall(
        rf"mmap\(NULL, {size}, PROT_READ\|PROT_WRITE, MAP_PRIVATE\|MAP_ANONYMOUS, -1, 0\)\s+= (0x[0-9a-f]+)",
        trace,
    )
    assert len(addresses) == 1, (case.label, size, trace)
    assert re.search(rf"munmap\({addresses[0]}, {size}\)\s+= 0", trace), trace


def cli(tmp, lib, case, obj, exe):
    env = minimal(lib)
    src = tmp / "test.nova"
    src.write_text(case.source)
    trace = tmp / "execs"
    cmd = [
        PYTHON,
        "-S",
        DRIVER,
        "--array-stack",
        "--stack-capacity",
        str(case.capacity),
        src,
    ]
    extra = tmp / "cli.o"
    extra.unlink(missing_ok=True)
    sp.run([*cmd, "--object", "-o", extra], env=env, check=True)
    assert obj.read_bytes() == extra.read_bytes()
    out = tmp / "cli"
    out.unlink(missing_ok=True)
    sp.run(
        [
            "/usr/bin/strace",
            "-f",
            "-qq",
            "-s",
            "4096",
            "-e",
            "trace=execve,execveat",
            "-o",
            trace,
            *cmd,
            "-o",
            out,
        ],
        env=env,
        check=True,
    )
    raw = trace.read_text()
    calls = re.findall(r'execve\("([^"]+)"', raw)
    assert (
        calls == [str(PYTHON), env["LLD"]]
        and "execveat(" not in raw
        and "detached" not in raw
    ), raw
    assert out.read_bytes() == exe.read_bytes()
    execute(out, case)


def native(tmp, case, lib, multiple, check_cli):
    os.environ["NOVA_LLVM_LIB"] = lib
    obj = tmp / "code.o"
    exe = tmp / "native"
    ir = lower(case.source, capacity=case.capacity, multiple=multiple)
    build.write_object(ir, obj)
    build.link(obj, exe)
    execute(exe, case, limited=case.label == "limited")
    if not multiple and case.label in (
        "example-3",
        "early",
        "returned",
        "loop-early",
        "default",
    ):
        trace_memory(tmp, exe, case)
    if (
        check_cli
        and not multiple
        and case.label
        in (
            "example-2",
            "example-3",
            "early",
            "overflow-before-full",
            "overlap",
            "loop",
            "default",
        )
    ):
        cli(tmp, lib, case, obj, exe)
    return sha256(exe.read_bytes()).digest()


def reference(tmp, case, cc, sanitize):
    src = tmp / "code.c"
    exe = tmp / "ref"
    text = optimize(case.source, compact=True, library=False)[0].build(False)
    src.write_text(text)
    build_c(cc, f"-DNOVA_CAP={case.capacity}", src, "-o", exe, san=sanitize)
    execute(exe, case, limited=case.label == "limited")


def instrument(tmp, case):
    src = tmp / "san.ll"
    exe = tmp / "ir-san"
    ir = lower(case.source, capacity=case.capacity)
    src.write_text(ir.replace(") {\n", ") sanitize_address {\n"))
    build_c("clang", "-x", "ir", src, "-o", exe, san=True)
    if case.label == "example-3":
        names = sp.check_output(["nm", exe], text=True)
        assert "__asan_init" in names
        body = sp.check_output(["objdump", "-d", exe], text=True)
        code = body.split("<fn_increment>:", 1)[1].split("\n\n", 1)[0]
        assert "__asan_report_load" in code and "__asan_report_store" in code
    execute(exe, case)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--cli", action="store_true")
    p = parser.parse_args()
    if not __debug__ or p.sanitize and p.cli:
        parser.error("keep assertions, separate sanitized runs")
    build.target()
    programs = [*cases(), Case("default", EXAMPLE, 1048576)]
    if not p.sanitize:
        programs.append(
            Case("limited", EXAMPLE, 2**27, trap=("17:5", "stack reservation failed"))
        )
    assert len({c.label for c in programs}) == len(programs)
    print(
        "programs",
        len(programs),
        "faults",
        sum(c.trap is not None for c in programs),
        flush=True,
    )
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        for cc in ("cc", "clang"):
            for case in programs:
                reference(tmp, case, cc, p.sanitize)
            print(cc, "ok", flush=True)
        if p.sanitize:
            for case in programs:
                instrument(tmp, case)
            print("IR ASan ok")
        else:
            for lib in p.lib or [os.environ["NOVA_LLVM_LIB"]]:
                for multi in (False, True):
                    hashes = [native(tmp, c, lib, multi, p.cli) for c in programs]
                    print(
                        Path(lib).name,
                        multi,
                        len(hashes),
                        sha256(b"".join(hashes)).hexdigest(),
                        flush=True,
                    )


if __name__ == "__main__":
    main()
