"""Descriptive code-size check after the timing study, for matching objects only."""

import csv
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

from fields import Fixed, HERE, PIE


def sizes(tmp):
    for series in ("fields1", "fields2"):
        with (HERE / series / "builds.csv").open() as manifest:
            for row in csv.DictReader(manifest):
                task, cc, mode = (row[k] for k in ("case", "tool", "mode"))
                assert cc in ("gcc", "clang")
                (tmp / "work.c").write_text(Fixed(task, mode).generate())
                sp.run([cc, *PIE, "-std=c11", "-c", "work.c", "-o", "work.o"],
                       check=True, cwd=tmp, timeout=60)
                assert sha256((tmp / "work.o").read_bytes()).hexdigest() == row["obj"]
                symbols = sp.check_output(["nm", "-S", "work.o"], text=True, cwd=tmp)
                size = sum(int(s.split()[1], 16) for s in symbols.splitlines()
                           if s.split()[-1].startswith("fn_work"))
                assert size > 0
                print(series, task, cc, mode, size)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        sizes(Path(work))
