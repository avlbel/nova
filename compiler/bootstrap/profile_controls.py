"""Damage only temporary copies of the pilot. Both readers must notice each change."""

from pathlib import Path
import sys
import tempfile

import profile_audit
import profile_cost


def check(source, summary):
    rows = (source / "raw.csv").read_text().splitlines(keepends=True)
    env = (source / "manifest.json").read_bytes()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "manifest.json").write_bytes(env)
        for field in ("order", "round", "name", "role", "ns", "rss_kib", "status", "stdout", "stderr", "lost"):
            data = rows[:]
            if field == "lost":
                data.pop()
            else:
                fields = data[1].strip().split(",")
                pos = rows[0].strip().split(",").index(field)
                fields[pos] = "-1"
                data[1] = ",".join(fields) + "\n"
            (root / "raw.csv").write_text("".join(data))
            for reader, args in ((profile_cost.read, ("pilot",)),
                                 (profile_audit.check, (iter(summary.splitlines()),))):
                try:
                    reader(root, *args)
                except (AssertionError, KeyError, ValueError):
                    continue
                raise AssertionError((reader.__module__, field))
            print("rejected", field)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    check(Path(sys.argv[1]), sys.stdin.read())
