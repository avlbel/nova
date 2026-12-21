"""Differential checks against independent scalar semantics and the C ABI."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from random import Random
import re
import signal
import subprocess as sp
import sys
import tempfile

from build import linker
from ir01 import optimize

HERE = Path(__file__).resolve().parent
DRIVER = HERE / "build.py"
NOVA = HERE.parents[1] / "nova01.py"
PROGRAMS = ("steps", "invoice", "threshold")
LOW, HIGH, TOP = -(2**31), 2**31 - 1, 2**64 - 1
SITES = (
    "1:46",
    "2:46",
    "3:46",
    "4:46",
    "5:46",
    "6:41",
    "7:42",
    "8:42",
    "9:45",
    "10:44",
    "11:32",
    "14:34",
)
PYTHON = Path(sys.executable).absolute()


class Trap(Exception):
    pass


def model(op, a, b, flag):
    def fail(reason):
        raise Trap(f"{SITES[op]}: Nova trap: {reason}\n")

    if op in (3, 4, 8, 9, 11):
        if op == 11 and (not flag or b == 0):
            return 0
        if not b:
            fail("zero divisor")
        if a == LOW and b == -1:
            fail("overflow")
        q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
        r = a - b * q
        if op == 11:
            return int(q > 9 or r == -1)
        return q if op in (3, 8) else r
    if op <= 10:
        value = -a if op == 10 else (a + b, a - b, a * b)[op % 5]
        lo, hi = (0, TOP) if op < 5 else (LOW, HIGH)
        if not lo <= value <= hi:
            fail("overflow")
        return value

    def call(k):
        return model(k, a, 2 if k == 1 else b, 0)

    if op in (12, 13):
        first, second = (1, 3) if op == 12 else (3, 1)
        return model(0, call(first), call(second), 0)
    if op == 14:
        return int(a != b)
    if op == 15:
        if a:
            call(3)
        return 1
    if op == 16:
        return sum(
            v if v % 2 == 0 else 1
            for i in range(1, a + 1)
            if i != b
            for v in range(i, i + 3)
        )
    assert op == 17
    return min(a, b)


def samples():
    rng = Random(201290)
    unsigned = [0, 1, 2, 2**32 - 1, 2**32, 2**63, TOP - 1, TOP]
    signed = [LOW, LOW + 1, -46341, -2, -1, 0, 1, 2, 46340, 46341, HIGH]
    for op in range(18):
        if op == 16:
            for n in (0, 1, 2, 7, 31, 255):
                for b in (0, 1, n // 2, n, n + 1, TOP):
                    yield op, n, b, 0
            continue
        edge = signed if 5 <= op <= 11 or op == 17 else unsigned
        for a in edge:
            for b in [0] if op == 10 else edge:
                for flag in range(2 if op == 11 else 1):
                    yield op, a, b, flag
        # The edge matrix covers traps. Keep random success vectors in
        # one process so the process launch count stays bounded.
        for _ in range(512):
            a, b = (rng.randint(edge[0], edge[-1]) for _ in range(2))
            t = op, a, b, rng.randrange(2)
            try:
                model(*t)
            except Trap:
                continue
            yield t


def exercise(exe):
    success, answer, errors = [], [], []
    for t in samples():
        raw = ("%d %d %d %d\n" % t).encode()
        try:
            expected = model(*t)
        except Trap as exc:
            errors.append((raw, str(exc).encode()))
        else:
            success.append(raw)
            answer.append(f"{expected}\n".encode())
    p = sp.run([exe], input=b"".join(success), capture_output=True, timeout=10)
    assert (p.returncode, p.stderr) == (0, b""), (exe, p.stderr[:250])
    assert p.stdout == b"".join(answer), exe
    for raw, why in errors:
        p = sp.run([exe], input=raw, capture_output=True, timeout=10)
        assert (p.returncode, p.stdout, p.stderr) == (-signal.SIGABRT, b"", why), (
            exe,
            raw,
            p.returncode,
            p.stdout,
            p.stderr,
            why,
        )
    return len(success), len(errors)


def cc_flags(cc, san):
    if not san:
        return []
    flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    return flags


def abi(tmp, san, versions):
    src = HERE / "probe.nova"
    code = optimize(src.read_text(), compact=True)[0].build(True)
    work = tmp / "probe.c"
    work.write_text(code)
    for cc in ("cc", "clang"):
        exe = tmp / cc
        sp.run(
            [
                cc,
                "-std=c11",
                "-O2",
                *cc_flags(cc, san),
                work,
                HERE / "probe.c",
                "-o",
                exe,
            ],
            check=True,
        )
        print("ABI", cc, "sanitize", san, *exercise(exe), flush=True)
    if not san:
        for lib in versions:
            obj = tmp / "module.o"
            command = [PYTHON, "-S", DRIVER, "--library", "--object", src, "-o", obj]
            env = minimal(lib)
            sp.run(command, env=env, check=True)
            blob = obj.read_bytes()
            sp.run(command, env=env, check=True)
            assert obj.read_bytes() == blob
            exe = tmp / "probe"
            sp.run(["cc", "-O2", HERE / "probe.c", obj, "-o", exe], check=True)
            print(
                "ABI",
                Path(lib).name,
                *exercise(exe),
                sha256(blob).hexdigest(),
                flush=True,
            )


def minimal(lib):
    return dict(
        PATH="",
        LLD=linker(),
        NOVA_LLVM_LIB=str(lib),
        LC_ALL="C",
        PYTHONDONTWRITEBYTECODE="1",
    )


def traced(tmp, src, path, env):
    trace = tmp / "execs"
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
            PYTHON,
            "-S",
            DRIVER,
            src,
            "-o",
            path,
        ],
        check=True,
        env=env,
    )
    text = trace.read_text()
    calls = re.findall(r'execve\("([^"]+)"', text)
    assert calls == [str(PYTHON), env["LLD"]] and "execveat(" not in text, text
    assert "detached" not in text, text


FAIL = {
    "first": ("fn main()->i32{return (2147483647 + 1)/(3 - 3)}", "1:24", "overflow"),
    "second": (
        "fn main()->i32{return (1/0) + (2147483647 + 1)}",
        "1:24",
        "zero divisor",
    ),
    "neg": ("fn main()->i32{return -(-2147483648)}", "1:23", "overflow"),
    "rem": ("fn main()->i32{return -2147483648 % -1}", "1:23", "overflow"),
}


def run(exe, want):
    try:
        p = sp.run(
            [exe],
            capture_output=True,
            env={"PATH": ""},
            timeout=0.25 if want is None else 10,
        )
    except sp.TimeoutExpired as e:
        assert want is None and not e.stdout and not e.stderr
        return
    assert (p.returncode, p.stdout, p.stderr) == want, (
        exe,
        p.returncode,
        p.stdout,
        p.stderr,
        want,
    )


def programs(tmp, versions, trace):
    cases = {
        key: ((HERE / (key + ".nova")).read_text(), (0, b"", b"")) for key in PROGRAMS
    }
    for key, (text, site, why) in FAIL.items():
        cases[key] = (
            text,
            (-signal.SIGABRT, b"", f"{site}: Nova trap: {why}\n".encode()),
        )
    cases["exit"] = "fn main()->i32{return -7}", (249, b"", b"")
    cases["spin"] = "fn main()->i32{loop {continue}}", None
    src = tmp / "case.nova"
    exe = tmp / "out"
    for key, (text, want) in cases.items():
        src.write_text(text)
        code = optimize(text, compact=True, library=False)[0].build(False)
        for cc in ("cc", "clang"):
            sp.run(
                [cc, "-std=c11", "-O2", "-x", "c", "-", "-o", exe],
                input=code.encode(),
                check=True,
            )
            run(exe, want)
        for lib in versions:
            env = minimal(lib)
            if trace and key in PROGRAMS:
                traced(tmp, src, exe, env)
            else:
                sp.run([PYTHON, "-S", DRIVER, src, "-o", exe], check=True, env=env)
            blob = exe.read_bytes()
            run(exe, want)
            sp.run([PYTHON, "-S", DRIVER, src, "-o", exe], check=True, env=env)
            assert exe.read_bytes() == blob
            if key in PROGRAMS:
                deps = sp.check_output(["readelf", "-d", exe], text=True)
                assert re.findall(r"Shared library: \[([^]]+)\]", deps) == ["libc.so.6"]
                print(
                    key, Path(lib).name, len(blob), sha256(blob).hexdigest(), flush=True
                )
    print(
        "programs per toolchain",
        len(cases),
        "traces",
        len(versions) * len(PROGRAMS) if trace else 0,
    )


def refusals(tmp, lib):
    env = minimal(lib)
    out = tmp / "result"
    src = tmp / "case.nova"
    out.write_bytes(b"keep")
    for text in (
        "fn main()->i32{return missing}",
        "fn main()->i32{var xs=Array<usize>()\nreturn 0}",
    ):
        src.write_text(text)
        p = sp.run([PYTHON, "-S", DRIVER, src, "-o", out], capture_output=True, env=env)
        assert p.returncode == 1 and not p.stdout and out.read_bytes() == b"keep"
        if "missing" in text:
            c = sp.run(
                [PYTHON, "-S", NOVA, "--opt-ir", "--check", src],
                capture_output=True,
                env=env,
            )
            assert c.stderr == p.stderr and c.returncode == p.returncode
        else:
            assert b"unsupported" in p.stderr
    src.write_text((HERE / "steps.nova").read_text())
    for missing in ("NOVA_LLVM_LIB", "LLD"):
        p = sp.run(
            [PYTHON, "-S", DRIVER, src, "-o", out],
            env=dict(env, **{missing: "/missing/component"}),
            capture_output=True,
        )
        assert (
            p.returncode == 1
            and out.read_bytes() == b"keep"
            and b"/missing/component" in p.stderr
        )
    p = sp.run(
        [PYTHON, "-S", NOVA, "--opt-ir", src, "-o", out], env=env, capture_output=True
    )
    assert p.returncode == 1 and b"'cc'" in p.stderr and out.read_bytes() == b"keep"
    print("refusals and missing components ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    libs = args.lib or [os.getenv("NOVA_LLVM_LIB", "libLLVM.so.19.1")]
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        if not args.sanitize:
            programs(tmp, libs, args.trace)
            refusals(tmp, libs[0])
        abi(tmp, args.sanitize, libs)
