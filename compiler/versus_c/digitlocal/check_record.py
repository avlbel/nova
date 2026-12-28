"""Verify the flat and record baselines against D134's forward recurrence."""
from argparse import ArgumentParser
from itertools import product
import os
from pathlib import Path
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile

from local_time import rt
import check_foreign as oracle
from record_ref import source
from replay import instrumented


def driver():
    # Keep the allocation untyped for both views until solve reads it.
    # Full cases are initialized by fread, the empty case by memset.
    text = oracle.DRIVER
    for old, new in (("int32_t *input = malloc", "void *input = malloc"),
                     ("input[0] = INT32_MIN;", "if (!bytes) memset(input, 0, size);")):
        assert text.count(old) == 1
        text = text.replace(old, new)
    return text


def check(folder, cc, task, mode, text, san, inputs, count):
    flags = rt.flags(cc, san)
    width = len(rt.native.FIELDS[task])
    (folder/"work.c").write_text(text)
    (folder/"driver.c").write_text(driver())
    for unit in ("work", "driver"):
        opts = [f"-DWIDTH={width}"] if unit == "driver" else []
        sp.run([cc, *flags, *opts, "-c", unit+".c", "-o", unit+".o"],
               cwd=folder, check=True, timeout=60)
    if san:
        instrumented(folder/"work.o", "solve")
        instrumented(folder/"driver.o", "main")
    sp.run([cc, *flags, "driver.o", "work.o", *(["-no-pie"] if san else []), "-o", "app"],
           cwd=folder, check=True, timeout=60)
    inputs.seek(0)
    p = sp.run([folder/"app"], stdin=inputs, capture_output=True, timeout=60,
               env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    assert p.returncode == 0 and not p.stderr and p.stdout == pack("=Q", count), (
        task, mode, cc, san, p.returncode, p.stderr[:2000], p.stdout[:80])
    print(task, mode, cc, "san" if san else "release", count, "calls", flush=True)


def run(san):
    for task in rt.TASKS:
        apps = {"c": rt.native.foreign.source(task, "c"), "record": source(task)}
        with TemporaryDirectory() as work, TemporaryFile() as inputs:
            for count, rows in enumerate(oracle.examples(task), 1):
                oracle.pack(task, rows, inputs)
            assert count == {"S": 2507, "T": 2687}[task]
            inputs.write(pack("=Q", 2**64-1))
            for cc, mode in product(rt.CC, apps):
                check(Path(work), cc, task, mode, apps[mode], san, inputs, count)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    run(args.sanitize)
