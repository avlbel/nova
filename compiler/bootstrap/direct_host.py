"""Private B4 compiler with field targets for one copy of a direct call result or a record literal."""

from argparse import ArgumentParser
from pathlib import Path

import emit_host


def build(folder, cc="gcc", sanitize=False):
    return emit_host.build(folder, cc, sanitize, direct_copies=True)


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
