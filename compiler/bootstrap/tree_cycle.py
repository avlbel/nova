"""Rebuild only the parser extension from each preceding compiler's output."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess as sp
import sys
import sysconfig
import tempfile

import audit_cli
import host
import program_check
import tree_host
import verify as v

SAMPLES = (
    b"fn choose(a: i32,b: i32,p: bool) -> i32 { if p {return a}\nreturn b }",
    b"fn bad() { return x? }\nfn bad(missing",
    b"fn f(a: int[3..2]) {}",
    b'fn f() { let s = "\\ud83d\\ude42\\u0000" }',
)


def replies(cli, root):
    for sample in SAMPLES:
        (root / "run/sample.nova").write_bytes(sample)
        for mode in ("--inspect", "--emit-c --opt-ir"):
            yield audit_cli.call(cli, root, mode, 1)


def emit(cli, src, output, flags):
    sp.run(
        [sys.executable, "-S", cli, "--library", "--emit-c", *flags, src, "-o", output],
        check=True,
    )
    return output.read_bytes()


def cycle(root, original, template, src, expected, cc, opt, bindings, schedule):
    flags = ["--opt-ir"] if opt else []
    previous = original
    baseline = None
    for i in range(1, 4):
        folder = root / f"{cc}-{opt}-{i}"
        shutil.copytree(
            template,
            folder,
            ignore=shutil.ignore_patterns("__pycache__", tree_host.MODULE, "nova01.py"),
        )
        module = folder / tree_host.MODULE
        assert not module.exists()
        generated = emit(previous, src, folder / "lexer.c", flags)
        sp.run(
            [
                cc,
                *v.FLAGS,
                *(["-DNOVA_B4"] if bindings else []),
                *(["-DNOVA_ORDER"] if schedule else []),
                "-shared",
                "-I",
                sysconfig.get_path("include"),
                "-I",
                folder,
                v.HERE / "tree.c",
                "-o",
                module,
            ],
            check=True,
        )
        executable = module.read_bytes()
        print(
            cc,
            opt,
            i,
            len(generated),
            sha256(generated).hexdigest(),
            len(executable),
            sha256(executable).hexdigest(),
            flush=True,
        )
        if baseline is None:
            baseline = generated, executable
        assert generated == baseline[0], (cc, opt, i, "C")
        assert executable == baseline[1], (cc, opt, i, "module")
        previous = Path(shutil.copyfile(template / "nova01.py", folder / "nova01.py"))
        assert list(replies(previous, root)) == expected
    assert emit(previous, src, folder / "again.c", flags) == baseline[0]


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = ArgumentParser()
    parser.add_argument("--bindings", action="store_true")
    parser.add_argument("--schedule", action="store_true")
    args = parser.parse_args()
    schedule = args.schedule
    bindings = args.bindings or schedule
    if schedule:
        from order_check import program
    elif bindings:
        from bind_check import program
    else:
        program = program_check.program
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "run").mkdir()
        src = root / "parser.nova"
        src.write_text(program())
        original = host.build(root / "original", None)
        expected = list(replies(original, root))
        assert {x[0] for x in expected} == {0, 1}
        # Only the Python wrapper is copied from this template.
        template = root / "template"
        tree_host.build(template, bindings=bindings, schedule=schedule)
        syntax = template / "syntax01.py"
        code = syntax.read_text()
        anchor = "    def __init__(self, text):\n"
        assert code.count(anchor) == 1
        syntax.write_text(
            code.replace(
                anchor, anchor + '        raise AssertionError("Python parser used")\n'
            )
        )
        for cc in ("gcc", "clang"):
            for opt in (False, True):
                cycle(
                    root, original, template, src, expected, cc, opt, bindings, schedule
                )


if __name__ == "__main__":
    main()
