"""Reissue all reference binaries and compare four sets of Queue answers."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from native import expected, issue, study
from qualify import judge


def main():
    parser = ArgumentParser()
    parser.add_argument("vectors", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work, study():
        for (block, name), sha in sorted(expected().items()):
            exe = Path(work)/name
            info = issue(exe, "Q", block, name, None)
            checks = judge(exe, "Q", block, args.vectors)
            print(json.dumps([block, name, info["sha"], checks]), flush=True)
            assert info["sha"] == sha and set(checks.values()) == {"ok"}, (block, name, info, checks)
            exe.unlink()


if __name__ == "__main__":
    main()
