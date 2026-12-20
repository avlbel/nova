"""Inspect the actual routine reached by batch, recording static vector operations."""

from pathlib import Path
import re
import tempfile

import tally
import counts
from fusion import read
from mixed import HERE
from versus_c.residue.kernels import build, disassembly


def inspect(study, folder):
    archived = {
        (r["case"], r["tool"], r["mode"]): r for r in read(folder / "builds.csv")
    }
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "driver.c"
        path.write_bytes(study.driver_bytes)
        for key, k in study.programs():
            name, tool, mode = key
            if mode not in ("stream", "stream_count", "c", "correction", "two"):
                continue
            root = Path(work) / "_".join(key)
            row = build(root, tool, k, driver=path)
            assert all(
                row[field] == archived[key][field]
                for field in ("payload", "binary", "assembly")
            )
            symbol = "batch"
            text = disassembly(root / "app", symbol)
            targets = set(re.findall(r"(?:jmp|call)\s+\w+ <(fn_\w+(?:\.\w+)*)>", text))
            if targets:
                assert len(targets) == 1
                symbol = targets.pop()
                text = disassembly(root / "app", symbol)
            ops = [
                line.split("\t")[-1].strip().split()[0]
                for line in text.splitlines()
                if line.count("\t") >= 2
            ]
            vec = sorted(
                set(
                    op
                    for op in ops
                    if op.startswith(("vpadd", "vpsrl", "vpcmp", "vpmov"))
                )
            )
            print(
                name,
                tool,
                mode,
                symbol,
                len(ops),
                ops.count("sbb"),
                ",".join(vec) or "-",
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    inspect(counts.suite(), HERE / "counts")
    inspect(tally.suite(), HERE / "tally")
