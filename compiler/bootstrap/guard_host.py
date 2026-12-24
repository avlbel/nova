"""Private B4 CLI with conditional bindings. Keep the existing --places immutable."""

from argparse import ArgumentParser
from pathlib import Path
import tempfile

import emit_check
import guard_patch
import order_check
import tree_host
import whole_host


def build(folder, cc="gcc", sanitize=False):
    if not __debug__:
        raise RuntimeError("use Python without -O")
    if folder.exists():
        raise FileExistsError(folder)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe, code, _ = whole_host.cycle(root, cc, sanitize)
        base = order_check.program()
        parser = guard_patch.extend(base)
        definitions = emit_check.compile_source(exe, parser)
        generated = whole_host.unit(parser, definitions)
        whole_host.reject(parser, definitions)
        if emit_check.compile_source(exe, parser) != definitions:
            raise ValueError("unstable guard parser")

        def generate(source):
            if source != base:
                raise ValueError("unexpected parser source")
            return generated

        cli = tree_host.build(
            folder, cc, sanitize, schedule=True, packed=True, generate=generate
        )
        guard_patch.consumer(folder)
        (folder / "definitions.c").write_text(code)
        (folder / "bootstrap.c").write_bytes((root / "lexer.c").read_bytes())
        (folder / "parser.c").write_text(generated)
        (folder / "emit").write_bytes(exe.read_bytes())
        (folder / "emit").chmod(0o755)
        return cli


if __name__ == "__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
