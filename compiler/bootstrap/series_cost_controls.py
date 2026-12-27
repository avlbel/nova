"""Both readers must detect corruption of temporary copies of the pilot."""

from pathlib import Path
import sys
import tempfile

import series_cost
import series_cost_audit


def test(source, summary):
    rows = (source / "raw.csv").read_text().splitlines(keepends=True)
    env = (source / "manifest.json").read_bytes()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "manifest.json").write_bytes(env)
        for field in [*series_cost.FIELDS, "lost", "extra", "swapped"]:
            data = rows[:]
            if field == "lost":
                data.pop()
            elif field == "extra":
                data.append(data[-1])
            elif field == "swapped":
                data[1], data[2] = data[2], data[1]
            else:
                fields = data[1].strip().split(",")
                pos = rows[0].strip().split(",").index(field)
                fields[pos] = "-1"
                data[1] = ",".join(fields) + "\n"
            (root / "raw.csv").write_text("".join(data))
            for reader, args in ((series_cost.read, ("pilot",)),
                                 (series_cost_audit.check, (iter(summary.splitlines()),))):
                try:
                    reader(root, *args)
                except (AssertionError, KeyError, ValueError):
                    continue
                raise AssertionError((reader.__module__, field))
            print("rejected", field)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    test(Path(sys.argv[1]), sys.stdin.read())
