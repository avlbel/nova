"""Perturb saved samples in a private copy to check the B4 measurement gate."""

from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
import shutil
import sys
import tempfile

import native_time as timing
import native_time_audit as independent


def reject(fn):
    try:
        with redirect_stdout(StringIO()):
            fn()
    except (ValueError, AssertionError):
        return
    raise AssertionError("corruption accepted")


def test(source, dest):
    shutil.copyfile(source / "manifest.json", dest / "manifest.json")
    with (source / "raw.csv").open(newline="") as stream:
        header, *original = csv.reader(stream)
    assert len(original) == 7680

    def write(rows):
        with (dest / "raw.csv").open("w", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows([header, *rows])

    for damage in ("short", "extra", "swap", "wrong-bytes", "zero", "rss"):
        rows = [r[:] for r in original]
        if damage == "short":
            rows.pop()
        elif damage == "extra":
            rows.append(rows[0])
        elif damage == "swap":
            rows[0], rows[1] = rows[1], rows[0]
        elif damage == "wrong-bytes":
            rows[0][-1] = str(int(rows[0][-1]) + 1)
        elif damage == "zero":
            rows[0][4] = "0"
        else:
            rows[0][5] = "-1"
        write(rows)
        reject(lambda: timing.read(dest, source.name))
        reject(lambda: independent.check(dest))
        print("rejected", damage)
    for check, repeat, allow in ((89, 110, True), (90, 100, False), (89, 111, False),
                                 (89, 90, True), (89, 89, False)):
        rows = [r[:] for r in original]
        for row in rows:
            _, _, name, role = row[:4]
            ns = 50 if "check" in role else 100
            if name == "generator" and role.startswith("clang"):
                ns = check if "check" in role else repeat if role.endswith("2") else 100
            row[4] = str(ns)
            row[5] = "0"
        write(rows)
        for fn in (lambda: timing.report(dest, source.name), lambda: independent.check(dest)):
            output = StringIO()
            with redirect_stdout(output):
                fn()
            assert output.getvalue().splitlines()[-1].split()[-1] == str(allow)
        print("synthetic", check, repeat, allow)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        test(Path(sys.argv[1]), Path(work))
