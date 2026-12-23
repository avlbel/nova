"""Build the separate single-return arithmetic compiler from Nova via Python."""

from argparse import ArgumentParser
import os
from pathlib import Path
import subprocess as sp
import tempfile

import emit_check
import verify as v

PREAMBLE = emit_check.PREAMBLE + (v.HERE / "arithmetic_runtime.h").read_text()


def build(path, cc="gcc", sanitize=False):
    flags = v.FLAGS + ["-DEMIT_RECORDS=1", "-DEMIT_MODULE=fn_emit_arithmetic"]
    if sanitize:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    with tempfile.TemporaryDirectory() as work:
        source = emit_check.program() + (v.HERE / "arithmetic.nova").read_text()
        (Path(work) / "lexer.c").write_text(v.check(source))
        sp.run(
            [cc, *flags, "-I", work, v.HERE / "emit_driver.c", "-o", path],
            check=True,
            timeout=120,
        )


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("output", type=Path)
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    build(args.output, args.cc, args.sanitize)
