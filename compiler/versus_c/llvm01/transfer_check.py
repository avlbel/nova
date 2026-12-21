"""Check one evaluation, first trap and byte parity at the pilot boundary."""

import argparse
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile

import loop_time
from transfer import program
from verify import DRIVER, HERE, PYTHON, minimal, run
from latency import digest, read
from loops import lower
from build import link, write_object

CALL = """fn value(x:usize)->usize {
    return x - 1 + 1 / x
}
fn divisible(x:usize)->bool {
    return value(x) % 11 == 0
}
fn main()->i32 {
    if divisible(12) && !divisible(11) { return 0 }
    return 1
}
"""


def check(work, cli):
    env = minimal(os.environ["NOVA_LLVM_LIB"])
    src = work / "unit.nova"
    out = work / "unit.o"
    exe = work / "app"
    matched = 0
    for folder, maker in (("loops", loop_time.program), ("transfer", program)):
        for row in read(HERE / folder / "builds.csv"):
            if row["tool"] != "gcc" or row["mode"] not in ("llvm", "multiple"):
                continue
            mode = row["mode"]
            src.write_text(maker(row["case"], mode).text)
            assert digest(src) == row["source"]
            if cli:
                options = ["--multiple"] if mode == "multiple" else []
                sp.run(
                    [
                        PYTHON,
                        "-S",
                        DRIVER,
                        "--library",
                        "--object",
                        *options,
                        src,
                        "-o",
                        out,
                    ],
                    env=env,
                    check=True,
                )
            else:
                write_object(lower(src.read_text(), mode), out)
            assert digest(out) == row["obj"], row
            matched += 1
    assert matched == 12
    print("matched", matched)
    for mode in ("llvm", "multiple"):
        for bad in (False, True):
            text = CALL.replace("divisible(12)", "divisible(0)") if bad else CALL
            ir = lower(text, mode, library=False)
            assert ir.count("call i64 @fn_value(") == 1
            assert ("mul i64" in ir) == (mode == "multiple")
            write_object(ir, out)
            link(out, exe)
            want = (
                (-signal.SIGABRT, b"", b"2:12: Nova trap: overflow\n")
                if bad
                else (0, b"", b"")
            )
            run(exe, want)
            if cli:
                src.write_text(text)
                options = ["--multiple"] if mode == "multiple" else []
                old = digest(exe)
                sp.run(
                    [PYTHON, "-S", DRIVER, *options, src, "-o", exe],
                    env=env,
                    check=True,
                )
                assert digest(exe) == old
                run(exe, want)
                sp.run(
                    [PYTHON, "-S", DRIVER, *options, "--emit-llvm", src, "-o", out],
                    env=env,
                    check=True,
                )
                assert out.read_text() == ir
        if cli:
            src.write_text("fn main()->i32 { var a=Array<usize>()\nreturn 0 }")
            old = digest(exe)
            p = sp.run(
                [PYTHON, "-S", DRIVER, *options, src, "-o", exe],
                env=env,
                capture_output=True,
            )
            assert (
                p.returncode == 1 and b"unsupported" in p.stderr and digest(exe) == old
            )
    print("one call, return and first trap verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.cli)
