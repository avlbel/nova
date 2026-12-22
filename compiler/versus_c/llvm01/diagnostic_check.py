"""Cross the old and new CLI and render failures on the existing input corpus."""

from collections import Counter
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_cost import BASE, NEW, s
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


def check(tmp):
    trees = s.install(tmp, dict(base=s.files(BASE), related=s.files(NEW)))
    base, new = trees["base", "warm"], trees["related", "warm"]
    src = tmp / "input.nova"
    for mode, flags in (
        ("C11", []),
        ("IR", ["--opt-ir"]),
        ("LLVM", ["--backend", "llvm"]),
    ):
        totals = Counter()
        for name, library, text in sources():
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
                totals[row["code"]] += 1
        print(mode, sum(totals.values()), dict(totals), flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("keep assertions")
    with TemporaryDirectory() as work:
        check(Path(work))
