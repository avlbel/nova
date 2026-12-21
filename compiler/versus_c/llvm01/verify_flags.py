"""Reproduce the measured objects through the pilot CLI without cc on PATH."""

import os
from pathlib import Path
import tempfile
import subprocess as sp

import div_time
from runtime import HERE, read, digest
from verify import DRIVER, minimal, PYTHON


def verify(tmp, folder, experiment, flag, mode):
    src = tmp / "work.nova"
    out = tmp / "work.o"
    refs = {
        (r["case"], r["mode"]): r["obj"]
        for r in read(HERE / folder / "builds.csv")
        if r["tool"] == "gcc" and r["mode"] in ("llvm", mode)
    }
    assert len(refs) == 2 * len(experiment.TASKS)
    env = minimal(os.environ["NOVA_LLVM_LIB"])
    for (task, variant), expected in refs.items():
        src.write_text(experiment.code(task, variant))
        out.unlink(missing_ok=True)
        args = [
            PYTHON,
            "-S",
            DRIVER,
            "--library",
            "--borrow",
            "--object",
            src,
            "-o",
            out,
        ]
        if variant == mode:
            args.append(flag)
        sp.run(args, env=env, check=True)
        assert digest(out.read_bytes()) == expected, (task, variant)
    print("verified", folder, len(refs))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        verify(Path(work), "div", div_time, "--prepare-remainder", "prepared")
