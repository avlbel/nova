"""Tie vectorization remarks to the exact objects and locate fallback loops."""

from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import reduce_factors
from mixed import HERE
from versus_c.residue.kernels import build, disassembly, digest, FLAGS
from versus_c.calls.measure import read


def section(path):
    out = path.with_suffix(".bin")
    sp.run(["objcopy", "-O", "binary", "-j", ".text", path, out], check=True)
    return out.read_bytes()


def remarks(folder, tool, k):
    source = (folder / "work.c").read_text()
    if tool == "gcc":
        opts = ["-fopt-info-vec-optimized"]
        if getattr(k, "no_vectorize", False):
            opts += ["-fno-tree-loop-vectorize", "-fno-tree-slp-vectorize"]
    else:
        opts = ["-Rpass=loop-vectorize", "-Rpass-missed=loop-vectorize"]
        if getattr(k, "no_vectorize", False):
            opts += ["-fno-vectorize", "-fno-slp-vectorize"]
    child = sp.run(
        [
            "cc" if tool == "gcc" else tool,
            *FLAGS,
            *opts,
            "-std=c11",
            "-c",
            "work.c",
            "-o",
            "remarks.o",
        ],
        capture_output=True,
        text=True,
        cwd=folder,
        check=True,
    )
    original = section(folder / "work.o")
    assert section(folder / "remarks.o") == original
    print("text", digest(original)[:16])
    for row in child.stderr.splitlines():
        if re.search(
            r"vectorized loop|loop vectorized|loop not vectorized|vectorization is not beneficial",
            row,
        ):
            print(row, source.splitlines()[int(row.split(":")[1]) - 1].strip())
    if "--source" in sys.argv:
        for i, line in enumerate(source.splitlines(), 1):
            if line.startswith(("if (v_", "if(!", "resize_frame(", "for(", "} else {")):
                print(i, line)


def inspect(study, root, ignore=("rust", "go", "cpp", "goose")):
    archived = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "driver.c"
        path.write_bytes(study.driver_bytes)
        for key, k in study.programs():
            name, tool, mode = key
            if mode in ignore:
                continue
            folder = Path(work) / "_".join(key)
            row = build(folder, tool, k, driver=path)
            assert all(
                row[field] == archived[key][field]
                for field in ("payload", "binary", "assembly")
            ), key
            print("kernel", *key)
            remarks(folder, tool, k)
            body = disassembly(folder / "app", "batch")
            targets = set(re.findall(r"(?:jmp|call)\s+\w+ <(fn_\w+(?:\.\w+)*)>", body))
            for symbol in ["batch", *sorted(targets)]:
                lines = disassembly(folder / "app", symbol).splitlines()
                ops = [
                    s.split("\t")[-1].strip().split()[0]
                    for s in lines
                    if s.count("\t") >= 2
                ]
                print(
                    symbol,
                    len(ops),
                    "vpaddq",
                    ops.count("vpaddq"),
                    "sbb",
                    ops.count("sbb"),
                )
                if "--disassemble" in sys.argv:
                    print(*lines, sep="\n")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    inspect(reduce_factors.suite(), HERE / "reduce_factors")
