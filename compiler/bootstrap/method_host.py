"""Private B4 compiler with field targets for Pool and Store method results."""

from argparse import ArgumentParser
from pathlib import Path

import method_patch
import whole_host


def build(folder, cc="gcc", sanitize=False):
    return whole_host.build(folder, cc, sanitize, guards=True, snapshots=True, members=True,
                            parameters=True, indexed=True, elements=True, results=True,
                            values=True, receiver_profile=method_patch.ordered)


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
