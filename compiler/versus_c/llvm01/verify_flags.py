"""Reproduce the measured objects through the pilot CLI without cc on PATH."""

import os
from pathlib import Path
import tempfile
import subprocess as sp

import div_time
import power_time
import snap_time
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


def verify_power(tmp):
    flags = {
        "llvm": ["--prepare-remainder"],
        "proof": ["--remainder", "proof"],
        "both": ["--remainder", "mask"],
    }
    refs = {
        (r["case"], r["mode"]): r["obj"]
        for r in read(HERE / "power/builds.csv")
        if r["tool"] == "gcc" and r["mode"] in flags
    }
    assert len(refs) == len(power_time.TASKS) * len(flags)
    env = minimal(os.environ["NOVA_LLVM_LIB"])
    src, out = tmp / "input.nova", tmp / "output.o"
    for (task, variant), expected in refs.items():
        src.write_text(power_time.maker(task, variant).text)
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
        sp.run([*args, *flags[variant]], env=env, check=True)
        assert digest(out.read_bytes()) == expected, (task, variant)
    print("verified power", len(refs))


def verify_snapshot(tmp):
    refs = {
        (r["case"], r["mode"]): r["obj"]
        for r in read(HERE / "snap/builds.csv")
        if r["tool"] == "gcc" and r["mode"] in ("llvm", "snapshot")
    }
    assert len(refs) == 2 * len(snap_time.TASKS)
    src, out = tmp / "writes.nova", tmp / "writes.o"
    for (task, variant), expected in refs.items():
        src.write_text(snap_time.maker(task, variant).text)
        out.unlink(missing_ok=True)
        args = [
            PYTHON,
            "-S",
            DRIVER,
            "--library",
            "--write",
            "--object",
            src,
            "-o",
            out,
        ]
        if variant == "snapshot":
            args.append("--fixed-fields")
        sp.run(args, env=minimal(os.environ["NOVA_LLVM_LIB"]), check=True)
        assert digest(out.read_bytes()) == expected, (task, variant)
    print("verified snapshot", len(refs))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        verify(Path(work), "div", div_time, "--prepare-remainder", "prepared")
        verify_power(Path(work))
        verify_snapshot(Path(work))
