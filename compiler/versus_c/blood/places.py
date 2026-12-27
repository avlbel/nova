"""Probe field-sensitive borrowing after an edit, with both warm and fresh checks."""

import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

SOURCE = Path(__file__).with_suffix(".blood").read_text()


def package(root):
    folder = Path(root) / "places"
    folder.mkdir()
    sp.run(["git", "init", "-q"], cwd=folder, check=True)
    (folder / "package.blood").write_text('Package {\n    name: "places"\n    version: "0.1.0"\n}\n')
    return folder


def check(folder, text, reject):
    (folder / "lib.blood").write_text(text)
    env = dict(os.environ, BLOOD_CACHE_DIR=str(folder.parent / "cache"))
    p = sp.run(["blood", "check"], cwd=folder, env=env, text=True, capture_output=True, timeout=120)
    out = p.stdout + p.stderr
    assert p.returncode == int(reject), out
    if reject:
        for hint in ("live_view", "lib.blood:19:5", "lib.blood:18:13"):
            assert hint in out, out
    else:
        test = sp.run(["blood", "test"], cwd=folder, env=env, check=True,
                      capture_output=True, text=True, timeout=120)
        assert "passed=1" in test.stdout + test.stderr, test
    return p.returncode


def probe():
    with TemporaryDirectory() as work:
        warm = package(work)
        for caller in ("relay", "edit"):
            call = f"    {caller}(mut p)"
            read = '    assert s == "f"'
            sibling = SOURCE.replace("    relay(mut p)", call)
            conflict = sibling.replace("p.right =", "p.left =")
            ended = conflict.replace(call + "\n" + read, read + "\n" + call)
            assert sibling != conflict != ended
            for name, text in (("sibling", sibling), ("conflict", conflict), ("ended", ended)):
                with TemporaryDirectory() as fresh:
                    a = check(warm, text, name == "conflict")
                    b = check(package(fresh), text, name == "conflict")
                    assert a == b
                    print(caller, name, a, b)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    probe()
