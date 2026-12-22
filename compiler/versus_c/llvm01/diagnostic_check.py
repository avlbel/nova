"""Cross the old and new CLI and render failures on the existing input corpus."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_cost import MOVED, branches, s, study, study_flags
from detach_check import sources


def invoke(root, src, flags):
    p = sp.run(
        [sys.executable, "-S", root / "nova01.py", src.name, "--inspect", *flags],
        env={"PATH": "", "PYTHONHASHSEED": "0"},
        cwd=src.parent,
        capture_output=True,
        timeout=30,
    )
    assert p.returncode in (0, 1) and b"Traceback" not in p.stderr, p.stderr
    return p.returncode, p.stdout, p.stderr


def corpus(moves, revision=None):
    yield from sources(revision)
    if moves:
        yield "transfer", True, MOVED.decode()
        yield "many", True, branches().decode()
        yield "cycle", True, "fn f(a: Array<i32>) { loop { let b=a } }"
        yield "read", True, "fn f(a: &Array<i32>) -> usize { let x=a\nreturn a.len }"
        yield (
            "exclusive",
            True,
            "fn f(a: &mut Array<i32>) -> usize { let x=a\nreturn a.len }",
        )


def check(tmp, args):
    first, second, _, _ = study(args)
    trees = s.install(tmp, dict(base=s.files(first), related=s.files(second)))
    base, new = trees["base", "warm"], trees["related", "warm"]
    src = tmp / "input.nova"
    for mode, flags in (
        ("C11", []),
        ("IR", ["--opt-ir"]),
        ("LLVM", ["--backend", "llvm"]),
    ):
        totals = Counter()
        for name, library, text in corpus(args.moves or args.reach or args.scope):
            src.write_text(text, encoding="utf-8")
            opts = flags + (["--library"] if library else [])
            original = invoke(base, src, opts)
            assert invoke(new, src, opts) == original, (mode, name, library)
            rc, out, err = invoke(new, src, [*opts, "--diagnostics=json"])
            assert (rc, out) == original[:2], (mode, name, library)
            if rc == 0:
                assert not err and not original[2] and isinstance(json.loads(out), dict)
                totals["ok"] += 1
            else:
                assert not out and len(err.splitlines()) == 1
                row = json.loads(err)
                assert row["source"] == src.name and isinstance(row["related"], list)
                line = "{source}: {pos}: {code}: {message}\n".format(**row)
                assert line.encode() == original[2], (mode, name, library)
                if args.moves or args.reach or args.scope:
                    prev_rc, prev_out, prev_err = invoke(
                        base, src, [*opts, "--diagnostics=json"]
                    )
                    assert (prev_rc, prev_out) == (rc, out)
                    if args.moves and row["code"] == "E_MOVE":
                        assert row["related"] and dict(row, related=[]) == json.loads(
                            prev_err
                        )
                        if name == "transfer":
                            assert [r["pos"] for r in row["related"]] == [
                                "3:17",
                                "5:17",
                            ]
                        if name == "cycle":
                            assert row["related"][0]["role"] == "loop"
                    else:
                        assert prev_err == err
                totals[row["code"]] += 1
        print(mode, sum(totals.values()), dict(totals), flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("keep assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    study_flags(parser)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        check(Path(work), args)
