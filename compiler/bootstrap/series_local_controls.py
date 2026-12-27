"""Both readers should reject altered process records. Only touch temporary copies."""

from io import StringIO
from pathlib import Path
import sys
import tempfile

import series_local
import series_local_review


def check(directory):
    folder = directory / "first"
    report = (directory / "report.txt").read_text()
    rows = (folder / "raw.csv").read_text().splitlines(keepends=True)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "manifest.json").write_bytes((folder / "manifest.json").read_bytes())
        for field in [*series_local.FIELDS, "lost", "extra", "swapped"]:
            data = rows[:]
            if field == "lost":
                data.pop()
            elif field == "extra":
                data.append(data[-1])
            elif field == "swapped":
                data[1], data[2] = data[2], data[1]
            else:
                fields = data[1].strip().split(",")
                fields[series_local.FIELDS.index(field)] = "-1"
                data[1] = ",".join(fields) + "\n"
            (root / "raw.csv").write_text("".join(data))
            for reader, args in [(series_local.read, ("first",)),
                                 (series_local_review.review, (StringIO(report),))]:
                try:
                    reader(root, *args)
                except AssertionError:
                    continue
                raise AssertionError((reader, field))
            print(field, "rejected twice")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("use Python without -O and supply the folder")
    check(Path(sys.argv[1]))
