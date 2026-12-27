"""Reproduce the reverse dependency and verdict-cache probe on a private copy."""

import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent


def probe(root):
    folder = root / "charges"
    folder.mkdir()
    sp.run(["git", "init", "-q"], cwd=folder, check=True)
    src = folder / "lib.blood"
    original = (HERE / src.name).read_text()
    src.write_text(original)
    (folder / "package.blood").write_bytes((HERE / "package.blood").read_bytes())

    def run(*cmd, failed=False, uncached=False):
        env = dict(os.environ, BLOOD_CACHE_DIR=str(root / "cache"))
        env.pop("BLOOD_NO_VERDICT_CACHE", None)
        if uncached:
            env["BLOOD_NO_VERDICT_CACHE"] = "1"
        p = sp.run(["blood", *cmd], cwd=folder, text=True, env=env, capture_output=True, timeout=120)
        out = p.stdout + p.stderr
        assert (p.returncode != 0) == failed, out
        return out

    def tests(label, executed, cached, failed=0, uncached=False):
        out = run("test", failed=bool(failed), uncached=uncached)
        counts = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", out)}
        assert counts["picked"] == 3 and counts["failed"] == failed, out
        assert counts["executed"] == executed and counts.get("cached", 0) == cached, out
        assert counts["passed"] == 3 - failed, out
        if failed:
            assert "charges.rounded charge" in out and "8 != 9" in out, out
        print(label, executed, cached, failed)

    run("check")
    callers = run("show", "--callers", "charges.charge")
    for name in ("invoice", "exact discount", "rounded charge"):
        assert "charges." + name in callers
    print(callers.strip())
    tests("initial", 3, 0)
    tests("same", 0, 3)
    assert original.count("due * 7 + 50") == 1
    src.write_text(original.replace("due * 7 + 50", "due * 7 + 0"))
    tests("changed", 2, 1, 1)
    tests("forced", 3, 0, 1, True)
    src.write_text(original)
    tests("restored", 0, 3)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        probe(Path(work))
