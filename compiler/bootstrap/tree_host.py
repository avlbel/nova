"""Install an isolated CLI whose entire syntax tree is supplied by Nova."""

from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import sysconfig
import tempfile
import unicodedata

import host
import program_check
import verify as v

MODULE = "_nova_parse" + sysconfig.get_config_var("EXT_SUFFIX")


def build(
    folder,
    cc="gcc",
    sanitize=False,
    *,
    c_source=None,
    bindings=False,
    schedule=False,
    packed=False,
    generate=None,
):
    bindings = bindings or schedule
    if sys.implementation.name != "cpython" or unicodedata.unidata_version != "15.0.0":
        raise RuntimeError("use CPython 3.12 with Unicode 15.0.0")

    def prepare(dst):
        entry = dst / "compiler01.py"
        source = entry.read_text()
        line = "from syntax01 import Parser, Error, Node, simple, prec"
        if source.count(line) != 1 or source.count("Parser(text).parse()") != 1:
            raise ValueError("review changed Parser usage")
        with tempfile.TemporaryDirectory() as work:
            flags = v.FLAGS.copy()
            if sanitize:
                flags += v.SAN
                if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            if bindings:
                import bind_check
                import bind_patch

                if c_source is not None:
                    raise ValueError("the B4 build requires its own tree adapter")
                flags.append("-DNOVA_B4")
                if schedule:
                    import order_check

                    flags.append("-DNOVA_ORDER")
                    program = order_check.program
                else:
                    program = bind_check.program
            else:
                program = program_check.program
            generator = v.check if generate is None else generate
            (Path(work) / "lexer.c").write_text(generator(program()))
            sp.run(
                [
                    cc,
                    *flags,
                    "-shared",
                    "-I",
                    sysconfig.get_path("include"),
                    "-I",
                    work,
                    "-I",
                    v.HERE,
                    c_source if c_source is not None else v.HERE / "tree.c",
                    "-o",
                    dst / MODULE,
                ],
                check=True,
            )
        shutil.copyfile(v.HERE / "materialize.py", dst / "materialize.py")
        adapter = (v.HERE / "tree_adapter.py").read_text()
        adapter = adapter.replace("@PACKED@", "yes" if packed else "no")
        adapter = adapter.replace("@SCHEDULE@", "yes" if schedule else "no")
        adapter = adapter.replace("@BINDINGS@", "yes" if bindings else "no")
        (dst / "tree_adapter.py").write_text(adapter.replace("@MODULE@", MODULE))
        entry.write_text(
            source.replace(
                line,
                "from syntax01 import Error, Node, simple, prec\nfrom tree_adapter import Parser",
            )
        )

        if bindings:
            bind_patch.install(dst)
        if schedule:
            import order_patch

            order_patch.install(dst)

    return host.build(folder, None, prepare=prepare)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    p.add_argument(
        "--bindings",
        action="store_true",
        help="B4 lexical resolution, excludes if/while let",
    )
    p.add_argument(
        "--schedule", action="store_true", help="B4 bindings and visit order"
    )
    args = p.parse_args()
    print(build(args.folder, args.cc, bindings=args.bindings, schedule=args.schedule))
