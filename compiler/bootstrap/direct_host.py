"""Private B4 compiler with field targets for one copy of a direct call result or a record literal."""

from argparse import ArgumentParser
from pathlib import Path

import direct_patch
import whole_host


def build(folder, cc="gcc", sanitize=False):
    return whole_host.build(folder, cc, sanitize, guards=True, snapshots=True, members=True,
                            parameters=True, indexed=True, elements=True, results=True,
                            values=True, receiver_profile=direct_patch.ordered)


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
