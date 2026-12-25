"""Paired full --check runs, comparing field links to --snapshots and Python."""

from argparse import ArgumentParser
import json
from pathlib import Path
import tempfile

import member_cases
import member_cli
from guard_cli import NEW
import snapshot_time as timing

ROUNDS = 80
GROUPS = {**timing.GROUPS, "fields": (36, 42)}


def inputs():
    texts = timing.inputs()
    for n in (16, 512):
        texts[f"mixed{n}"] = member_cases.mixed(n).encode()
        texts[f"payload{n}"] = member_cases.payload(n).encode()
        texts[f"unused{n}"] = member_cases.payload(n, access=False).encode()
    assert len(set(texts.values())) == len(texts) == 42
    return texts


def validate(save):
    data = json.loads((save / "host.json").read_text())
    for key, files in data["builds"].items():
        assert ("member_values.py" in files) == (key in NEW)
    for name in list(inputs())[36:]:
        assert all(row == ["ok", 0, "", ""] for row in data["docs"][name]["answers"].values())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            timing.run(Path(work), args.new, count, corpus=inputs, install=member_cli.install)
    save = args.new or args.match
    validate(save)
    timing.report(save, count, corpus=inputs, groups=GROUPS)
