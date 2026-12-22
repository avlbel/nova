"""Audit the candidate CLI in isolation, including imports and failing external tools."""

import argparse
from collections import Counter
import os
from pathlib import Path
import re
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_check import corpus
from start_defer import BASE, s, variant
from start_literal import literal

MAIN = b"fn main() -> i32 { return 7 }\n"


def invoke(folder, tree, args, env, trace=False):
    cmd = [sys.executable, "-S"]
    if trace:
        cmd.extend(["-X", "importtime"])
    cmd.extend([tree / "nova01.py", "input.nova", *args])
    p = sp.run(cmd, env=env, cwd=folder, timeout=30, capture_output=True)
    assert b"Traceback" not in p.stderr, (args, p.stderr[:300])
    return p.returncode, p.stdout, p.stderr


def imports(folder, trees, initial):
    env = {"PATH": "", "PYTHONHASHSEED": "0"}
    src = folder / "input.nova"
    for label, flags, text, needed in (
        ("check", ["--check"], MAIN, ()),
        ("inspect", ["--inspect"], MAIN, ("json",)),
        ("emit", ["--emit-c"], MAIN, ()),
        (
            "digits",
            ["--opt-ir", "--ir-digits", "--emit-c", "--library"],
            (s.sc.HERE / "direct.nova").read_bytes(),
            (),
        ),
        ("error", ["--check", "--diagnostics=json"], s.BAD, ("json",)),
        ("request", ["--check", "--diagnostics=json"], MAIN, ()),
        ("text", ["--check"], s.BAD, ()),
        ("string", ["--check"], (s.EX / "strings.nova").read_bytes(), ("json",)),
    ):
        src.write_bytes(text)
        for mode, path in trees.items():
            rc, out, err = invoke(folder, path, flags, env, True)
            assert rc == int(text == s.BAD)
            trace = set(
                re.findall(
                    r"^import time:.*\|\s*(json|subprocess)$",
                    err.decode(),
                    re.MULTILINE,
                )
            )
            expected = {"json", "subprocess"} if mode == "base" else set(needed)
            if initial:
                expected.add("json")
            assert trace == expected, (mode, label, trace)
        print(label, sorted(trace))


def external(folder, trees):
    src = folder / "input.nova"
    out = folder / "out"
    src.write_bytes(MAIN)
    fail = folder / "cc"
    fail.symlink_to("/bin/false")
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    for label, extra in (
        ("normal", {}),
        ("missing", {"PATH": "", "LLD": str(folder / "missing")}),
        ("failed", {"PATH": str(folder), "LLD": str(fail)}),
    ):
        for backend in ("c11", "llvm"):
            replies = []
            for tree in trees.values():
                out.write_bytes(b"keep")
                rc, stdout, stderr = invoke(
                    folder, tree, ["--backend", backend, "-o", "out"], {**env, **extra}
                )
                assert not stdout
                if label == "normal":
                    assert not rc and not stderr, (backend, rc, stderr[:300])
                    p = sp.run([out], capture_output=True, timeout=10)
                    assert (p.returncode, p.stdout, p.stderr) == (7, b"", b"")
                else:
                    assert rc == 1 and stderr and out.read_bytes() == b"keep", (
                        label,
                        rc,
                        stderr,
                    )
                    # Normalize only the random per-link directory, keeping the
                    # actual filenames, startup objects and linker options.
                    if backend == "llvm" and label == "failed":
                        pat = re.escape(os.fsencode(folder)) + rb"/tmp[a-z0-9_]+/"
                        stderr, changed = re.subn(pat, b"<link>/", stderr)
                        assert changed == 2, stderr
                replies.append((rc, stdout, stderr))
            assert replies[0] == replies[1], (label, backend, replies)
            print(label, backend, "ok")


def compare(folder, trees):
    src = folder / "input.nova"
    totals = Counter()
    env = {"PATH": "", "PYTHONHASHSEED": "0"}
    for name, library, text in corpus(True, BASE):
        src.write_text(text)
        for mode, options in (
            ("plain", []),
            ("ir", ["--opt-ir"]),
            ("digits", ["--opt-ir", "--ir-digits"]),
        ):
            for action in ("--emit-c", "--inspect"):
                args = [action, *options]
                if library:
                    args.append("--library")

                def pair(flags):
                    a, b = (invoke(folder, path, flags, env) for path in trees.values())
                    assert a == b and a[0] in (0, 1), (name, flags, a[0], b[0])
                    return a[0]

                rc = pair([*args, "--diagnostics=json"])
                if rc:
                    assert pair(args) == rc
                totals[mode, action, rc] += 1
    print(dict(totals))
    assert sum(totals.values()) == 242 * 3 * 2


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--initial", action="store_true")
    p.add_argument("--accept")
    p.add_argument("--corpus", action="store_true")
    args = p.parse_args()
    base = s.files(BASE)
    candidate = variant(base, True) if args.initial else literal(base)
    if args.accept:
        actual = s.files(args.accept)
        assert candidate == actual
        candidate = actual
    with TemporaryDirectory() as work:
        root = Path(work)
        trees = {
            mode: path
            for (mode, cache), path in s.install(
                root, dict(base=base, both=candidate)
            ).items()
            if cache == "warm"
        }
        if args.corpus:
            compare(root, trees)
        else:
            imports(root, trees, args.initial)
            external(root, trees)


if __name__ == "__main__":
    main()
