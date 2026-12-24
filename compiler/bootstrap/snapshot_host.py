"""Private B4 host with conditional snapshot types and call order."""

from argparse import ArgumentParser
from pathlib import Path

import whole_host


def build(folder, cc="gcc", sanitize=False):
    return whole_host.build(folder, cc, sanitize, guards=True, snapshots=True)


if __name__ == "__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
