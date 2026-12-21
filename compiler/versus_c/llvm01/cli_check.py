"""Exercise the installed-style CLI in a source-only tree with no C headers."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile

import borrow_check as bc
from detach_check import COMPILER, sources
from front_cost import TASKS, source, stack
from latency import digest, read
import owner_check as oc
from owner_cases import Case, cases, EXAMPLE
from verify import DRIVER, HERE, minimal, NOVA, PYTHON
import write_check as wc


def tree(tmp):
    root = tmp / "compiler"
    (root / "llvm_backend01").mkdir(parents=True)
    for folder in (COMPILER, COMPILER / "llvm_backend01"):
        for p in folder.glob("*.py"):
            if not p.name.startswith("test_"):
                shutil.copyfile(p, root / p.relative_to(COMPILER))
    assert not list(root.rglob("*.h")) and not (root / "versus_c").exists()
    return root / "nova01.py"


def call(tmp, tool, env, *flags, trace=False):
    cmd = [PYTHON, "-BS", tool, *flags, tmp / "input.nova"]
    if trace:
        log = tmp / "execs"
        cmd = [
            "/usr/bin/strace",
            "-f",
            "-qq",
            "-s",
            "4096",
            "-o",
            log,
            "-e",
            "trace=%file",
            *cmd,
        ]
    p = sp.run(cmd, env=env, cwd=tmp, capture_output=True, timeout=60)
    assert b"Traceback" not in p.stderr and p.returncode in (0, 1), (
        cmd,
        p.stderr[:500],
    )
    if not p.returncode:
        assert not p.stderr, (cmd, p.stderr[:500])
    if trace:
        text = log.read_text()
        expected = [str(PYTHON)]
        if trace == "link":
            expected.append(env["LLD"])
        assert re.findall(r'execve\("([^"]+)"', text) == expected
        assert "execveat(" not in text and "detached" not in text
        assert not re.search(r'\.h"', text)
    return p


def check(tmp, tool, env, *flags, trace=False):
    p = call(tmp, tool, env, *flags, trace=trace)
    assert not p.returncode, (flags, p.stderr[:500])
    return p.stdout


def corpus(tmp, tool):
    totals = Counter()
    env = dict(PATH="", NOVA_LLVM_LIB=str(tmp / "absent"), LLD=str(tmp / "absent"))
    src = tmp / "input.nova"
    out = tmp / "result"
    out.write_bytes(b"keep")
    for name, lib, text in sources():
        src.write_text(text)
        flags = ["--library"] if lib else []
        original = call(tmp, NOVA, env, *flags, "--inspect")
        args = ["--backend", "llvm", *flags]
        new = call(tmp, tool, env, *args, "--inspect")
        again = call(tmp, tool, env, *args, "--check")
        assert (new.returncode, new.stderr) == (again.returncode, again.stderr)
        assert not again.stdout
        if original.returncode:
            assert (new.returncode, new.stdout, new.stderr) == (
                1,
                b"",
                original.stderr,
            ), (name, lib, new.stderr, original.stderr)
            totals["source"] += 1
        elif new.returncode:
            assert b"E_LLVM_SCOPE" in new.stderr and not new.stdout, (
                name,
                lib,
                new.stderr,
            )
            totals["scope"] += 1
        else:
            assert json.loads(new.stdout) == json.loads(original.stdout), (name, lib)
            totals["ok"] += 1
        if new.returncode:
            failed = call(tmp, tool, env, *args, "--emit-llvm", "-o", out)
            assert failed.stderr == new.stderr and failed.returncode == 1
            assert out.read_bytes() == b"keep"
        assert src.read_text() == text
    print("corpus", dict(totals), flush=True)


def archived(tmp, tool, lib, match):
    env = minimal(lib)
    absent = str(tmp / "missing")
    src = tmp / "input.nova"
    out = tmp / "output"
    ref = tmp / "pilot"
    rows = read(HERE / "front_cost/builds.csv")
    assert len(rows) == len(TASKS) * 2
    for row in rows:
        t, v = row["task"], int(row["edit"])
        src.write_text(source(t, v))
        assert digest(src) == row["source"]
        args = ["--backend", "llvm"]
        pilot = ["--array-stack"] if stack(t) else []
        for flags, kind in (
            (["--emit-llvm"], "ir"),
            (["--object"], "obj"),
            ([], "link"),
        ):
            isolated = dict(env)
            if kind != "link":
                isolated["LLD"] = absent
            if kind == "ir":
                isolated["NOVA_LLVM_LIB"] = absent
            check(tmp, tool, isolated, *args, *flags, "-o", out, trace=kind)
            check(tmp, DRIVER, isolated, *pilot, *flags, "-o", ref)
            assert ref.read_bytes() == out.read_bytes()
            if kind == "ir":
                assert digest(out) == row["module"]
            if kind == "link":
                if match:
                    assert digest(out) == row["llvm"]
                p = sp.run([out], env={"PATH": ""}, capture_output=True, timeout=10)
                assert (p.returncode, p.stdout, p.stderr) == (v, b"", b"")
    before = out.read_bytes()
    for key in ("LLD", "NOVA_LLVM_LIB"):
        bad = call(tmp, tool, dict(env, **{key: absent}), *args, "-o", out)
        assert (
            bad.returncode == 1
            and b"missing" in bad.stderr
            and out.read_bytes() == before
        )
    print(Path(lib).name, "archive", len(rows), "match ELF", match, flush=True)


def owners(tmp, tool, lib):
    env = minimal(lib)
    src = tmp / "input.nova"
    out = tmp / "owner"
    programs = [
        *cases(),
        Case("default", EXAMPLE, 1048576),
        Case("limited", EXAMPLE, 2**27, trap=("17:5", "stack reservation failed")),
    ]
    for c in programs:
        src.write_text(c.source)
        flags = [] if c.label == "default" else ["--stack-capacity", str(c.capacity)]
        check(tmp, tool, env, "--backend", "llvm", *flags, "-o", out)
        oc.execute(out, c, limited=c.label == "limited")
        if c.label in ("early", "returned", "loop-early", "default"):
            oc.trace_memory(tmp, out, c)
    print(
        Path(lib).name,
        "owners",
        len(programs),
        sum(c.trap is not None for c in programs),
        flush=True,
    )


def libraries(tmp, tool, lib, sanitize):
    env = minimal(lib)
    src = tmp / "input.nova"
    obj = tmp / "module.o"
    for module, fixture in ((bc, "borrow"), (wc, "write")):
        src.write_text(module.MODULE)
        flags = ["--backend", "llvm", "--library"]
        if sanitize:
            ir = check(tmp, tool, env, *flags, "--emit-llvm").decode()
            bc.instrument(tmp, obj, ir)
        else:
            check(
                tmp,
                tool,
                dict(env, LLD=str(tmp / "absent")),
                *flags,
                "--object",
                "-o",
                obj,
                trace="object",
            )
            ref = tmp / "reference.o"
            check(tmp, DRIVER, env, "--library", "--" + fixture, "--object", "-o", ref)
            assert obj.read_bytes() == ref.read_bytes()
        vectors = bc.cases() if module is bc else wc.vectors()
        for cc in ["clang"] if sanitize else ["cc", "clang"]:
            label = "ASan" if sanitize else Path(lib).name + "-" + cc
            module.exercise(tmp, label, cc, obj, vectors, san=sanitize)
            module.owners(tmp, cc, sanitize, obj)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--corpus", action="store_true")
    mode.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        tool = tree(tmp)
        if args.corpus:
            corpus(tmp, tool)
        elif args.sanitize:
            libraries(tmp, tool, os.environ["NOVA_LLVM_LIB"], True)
        else:
            for lib in args.lib or [os.environ["NOVA_LLVM_LIB"]]:
                archived(tmp, tool, lib, lib == os.environ["NOVA_LLVM_LIB"])
                owners(tmp, tool, lib)
                libraries(tmp, tool, lib, False)
