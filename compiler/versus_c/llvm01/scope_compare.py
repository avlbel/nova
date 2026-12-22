"""Compare the pinned compiler revisions with and without a single renamed local."""

import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_check import invoke
from diagnostic_cost import SCOPE_BASE, SCOPE_NEW, s
from test_borrow_scope01 import BLOCK, NAME, ROW, LOCAL
from test_borrow_exit01 import EARLY, LEAVE, NEXT


def emit(tree, path, flags):
    return sp.check_output(
        [
            sys.executable,
            "-S",
            tree / "nova01.py",
            path.name,
            *flags,
            "--library",
            "--emit-c",
        ],
        cwd=path.parent,
        timeout=30,
    )


def compare(tmp):
    trees = s.install(tmp, dict(base=s.files(SCOPE_BASE), scope=s.files(SCOPE_NEW)))
    old, new = trees["base", "warm"], trees["scope", "warm"]
    path = tmp / "input.nova"
    examples = (NAME, ROW + BLOCK, ROW + LOCAL, ROW + EARLY, ROW + LEAVE, ROW + NEXT)
    for flags in ([], ["--opt-ir"], ["--backend", "llvm"]):
        opts = [*flags, "--library", "--diagnostics=json"]
        for i, source in enumerate(examples):
            path.write_text(source)
            code, out, err = invoke(old, path, opts)
            assert (code, out, json.loads(err)["code"]) == (1, b"", "E_BORROW")
            code, out, err = invoke(new, path, opts)
            if "llvm" in flags:
                assert (code, out, json.loads(err)["code"]) == (1, b"", "E_LLVM_SCOPE")
                continue
            assert code == 0 and not err
            summary = next(x for x in json.loads(out).values() if x["placement"])
            assert [x["above"] for x in summary["placement"]] == [None]
            if i >= 2:
                continue
            generated = emit(new, path, flags)
            path.write_text(source.replace("let r =", "let s =", 1))
            for tree in (old, new):
                assert invoke(tree, path, opts) == (0, out, b"")
                control = emit(tree, path, flags)
                assert control.count(b"v_s=") == 1
                assert generated == control.replace(b"v_s=", b"v_r=")
        print(flags or ["C11"], len(examples), "examples", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with TemporaryDirectory() as work:
        compare(Path(work))
