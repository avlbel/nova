"""Build the separate --schedule frontend with definitions from Nova itself."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

import emit_check
import scalar_check
import scalar_scope
import tree_host
import verify as v
from compiler01 import Compiler, ctype


def digest(data):
    return sha256(data.encode()).hexdigest()


def assemble(source, definitions):
    """The Python compiler still checks the entire module, including these bodies."""
    selected = dict(scalar_scope.extract(scalar_check.program()))
    comp = Compiler(source)
    raw = comp.build(library=True)
    bodies = "".join(comp.done.values())
    if not raw.endswith(bodies) or not bodies:
        raise ValueError("review changed library layout")
    decls = []
    names = re.findall(r"^\w+ fn_(\w+)\(", definitions, flags=re.MULTILINE)
    if names != list(selected):
        raise ValueError("missing, reordered or duplicate definitions")
    for name, fragment in selected.items():
        if source.count(fragment) != 1 or name not in comp.done:
            raise ValueError("different source for " + name)
        _, params, result, _ = comp.fns[name]
        arguments = ",".join(map(ctype, params.values())) or "void"
        decls.append(f"{ctype(result)} fn_{name}({arguments});\n")
    # Prototypes enforce the expected ABI in the same translation unit.
    remaining = "".join(c for k, c in comp.done.items() if k not in selected)
    return raw[: -len(bodies)] + "".join(decls) + definitions + remaining


def native(root, cc, sanitize, code):
    scratch = root / "lexer.c"
    scratch.write_text(code)
    exe = root / "emit"
    flags = v.FLAGS.copy()
    if sanitize:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    sp.run(
        [
            cc,
            *flags,
            "-Wno-parentheses-equality",
            "-I",
            root,
            v.HERE / "emit_driver.c",
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def cycle(root, cc, sanitize=False):
    """Compile the selected module twice. Stage two runs the first-stage definitions."""
    text = emit_check.program()
    sample = emit_check.library()
    raw = v.check(text)
    stage0 = native(root, cc, sanitize, raw)
    first = emit_check.compile_source(stage0, sample)
    rebuilt = assemble(text, first)
    if rebuilt == raw:
        raise ValueError("no substitution")
    stage1 = native(root, cc, sanitize, rebuilt)
    second = emit_check.compile_source(stage1, sample)
    if second != first or assemble(text, second) != rebuilt:
        raise ValueError("unstable definitions")
    return second


def build(folder, cc="gcc", sanitize=False):
    if not __debug__:
        raise RuntimeError("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        definitions = cycle(root, cc, sanitize)
        cli = tree_host.build(
            folder,
            cc,
            sanitize,
            schedule=True,
            generate=lambda src: assemble(src, definitions),
        )
        (folder / "definitions.c").write_text(definitions)
        (folder / "bootstrap.c").write_text((root / "lexer.c").read_text())
        (folder / "emit").write_bytes((root / "emit").read_bytes())
        (folder / "emit").chmod(0o755)
        return cli


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
