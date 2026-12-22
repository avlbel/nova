"""Cross the former compiler and the correction with a deliberately naive control."""

import json
from pathlib import Path
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_check import invoke
from diagnostic_cost import MOVE_NEW, REACH_NEW, s
from test_reachable_moves01 import EARLY, LIMIT

HARNESS = b"""
int main(void) {
    return fn_limited(false, true) != 13;
}
"""


def compare(tmp):
    old, new = s.files(MOVE_NEW), s.files(REACH_NEW)
    # Only for this counterfactual, allow an owner consumed on an exiting
    # arm to become the parent of an unrelated frame in a later block.
    code = new["compiler01.py"]
    check = "if v.t != t or k in self.moved:"
    assert code.count(check) == 1
    naive = dict(new)
    naive["compiler01.py"] = code.replace(check, "if v.t != t or self.moved.get(k):")
    dirs = s.install(tmp, dict(base=old, reach=new, naive=naive))
    src = tmp / "probe.nova"
    out = tmp / "app"
    src.write_text(LIMIT)
    for flags in ([], ["--opt-ir"]):
        outputs = {}
        for name in ("base", "reach", "naive"):
            tree = dirs[name, "warm"]
            status, stdout, stderr = invoke(tree, src, [*flags, "--library"])
            assert status == 0 and not stderr
            placement = json.loads(stdout)["limited"]["placement"]
            assert [v["above"] for v in placement] == [
                None,
                "a" if name == "naive" else None,
            ]
            c = sp.check_output(
                [
                    sys.executable,
                    "-S",
                    tree / "nova01.py",
                    src.name,
                    *flags,
                    "--library",
                    "--emit-c",
                ],
                cwd=tmp,
            )
            outputs[name] = stdout, c
            sp.run(
                ["cc", "-O2", "-std=c11", "-DNOVA_CAP=1", "-x", "c", "-", "-o", out],
                input=c + HARNESS,
                check=True,
                cwd=tmp,
            )
            p = sp.run([out], cwd=tmp, capture_output=True, timeout=10)
            expected = (
                (-signal.SIGABRT, b"10:9: Nova trap: stack capacity\n")
                if name == "naive"
                else (0, b"")
            )
            assert not p.stdout and (p.returncode, p.stderr) == expected, (
                name,
                flags,
                p.returncode,
                p.stderr,
            )
        assert outputs["base"] == outputs["reach"]
        print(flags or ["C11"], "identical inspect and C, naive control traps at 10:9")
    src.write_text(EARLY)
    for flags, expected in (
        ([], None),
        (["--opt-ir"], None),
        (["--backend", "llvm"], "E_LLVM_SCOPE"),
    ):
        opts = [*flags, "--library", "--diagnostics=json"]
        before = invoke(dirs["base", "warm"], src, opts)
        assert before[0] == 1 and json.loads(before[2])["code"] == "E_MOVE"
        after = invoke(dirs["reach", "warm"], src, opts)
        if expected:
            assert after[0] == 1 and json.loads(after[2])["code"] == expected
        else:
            assert after[0] == 0 and not after[2]
        print(flags or ["C11"], "E_MOVE ->", expected or "ok")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with TemporaryDirectory() as work:
        compare(Path(work))
