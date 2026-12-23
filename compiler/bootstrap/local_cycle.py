"""Build the source with the --schedule installations and exercise their output."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import local_check
import tree_host


def cycle(root, source, probe, audit, cases, *, mixed=None):
    src = root / "library.nova"
    src.write_text(source)
    original = Path(__file__).parent.parent / "nova01.py"
    runners = {}
    for cc in ("gcc", "clang"):
        out = root / cc
        if mixed:
            mixed(out, cc)
        else:
            tree_host.build(out, bindings=True, schedule=True, cc=cc)
        for tag, flags in [("plain", []), ("ir", ["--opt-ir"])]:

            def emit(cli):
                return sp.check_output(
                    [sys.executable, "-S", cli, *flags, "--library", "--emit-c", src],
                    timeout=45,
                )

            data = emit(out / "nova01.py")
            assert data == emit(original)
            print(cc, tag, len(data), sha256(data).hexdigest(), flush=True)
            (out / "lexer.c").write_bytes(data)
            exe = out / ("run-" + tag)
            sp.run(
                [
                    cc,
                    "-std=c11",
                    "-O2",
                    "-fPIC",
                    "-I",
                    out,
                    Path(__file__).parent / probe,
                    "-o",
                    exe,
                ],
                check=True,
            )
            runners[cc, tag] = exe
    check = audit(runners)
    check.add(source, True)
    for s in cases:
        check.add(s, True)
    check.report("scheduled")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = argparse.ArgumentParser()
    opt.add_argument("--random", type=int, default=200)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        cases = local_check.chain(
            local_check.priority(),
            local_check.samples(),
            local_check.generated(args.random, 2607),
        )
        cycle(
            Path(work), local_check.program(), "local_probe.c", local_check.Audit, cases
        )
