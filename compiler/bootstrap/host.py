"""Build a private Nova CLI. A regular checkout never loads the extension."""

import argparse
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess as sp
import sys
import sysconfig
import tempfile

import verify as v

ORIGINAL = "1d7843a8e514f47415c5e995a37f50c9a9d973c1372a48e37a9aad59c379e06a"
MODULE = "_nova_lex" + sysconfig.get_config_var("EXT_SUFFIX")


def rewrite(source):
    start = source.index("        self.items = []")
    end = source.index("        self.i = 0", start)
    lexer = source.index("ident = ")
    if sha256(source[lexer:end].encode()).hexdigest() != ORIGINAL:
        raise ValueError("review changed Python lexer before replacing it")
    load = f'''
# Only in an isolated bootstrap build. Resolve the sibling file explicitly.
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
_lexer_spec = spec_from_file_location("_nova_lex", Path(__file__).with_name("{MODULE}"))
try:
    _lexer = module_from_spec(_lexer_spec)
    _lexer_spec.loader.exec_module(_lexer)
except (ImportError, OSError) as exc:
    raise SystemExit(f"cannot load Nova lexer {MODULE}: {{exc}}") from None

'''
    at = source.index("class Parser:")
    return (
        source[:at]
        + load
        + source[at:start]
        + "        self.items = _lexer.items(text)\n"
        + source[end:]
    )


def build(folder, cc="gcc", sanitize=False, *, prepare=None):
    """Only create a new destination. Never install in the source tree."""
    root = v.HERE.parent
    syntax = (root / "syntax01.py").read_text()
    if cc:
        syntax = rewrite(syntax)
    folder.mkdir()
    for src in [root, root / "llvm_backend01"]:
        dst = folder / src.relative_to(root)
        dst.mkdir(exist_ok=True)
        for path in sorted(src.iterdir()):
            if path.name == "nova01.py":
                continue
            if path.suffix in (".py", ".h") and not path.name.startswith("test_"):
                shutil.copyfile(path, dst / path.name)
    if cc:
        with tempfile.TemporaryDirectory() as work:
            flags = v.FLAGS.copy()
            if sanitize:
                flags += v.SAN
                if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            code = v.check((v.HERE / "lexer.nova").read_text())
            (Path(work) / "lexer.c").write_text(code)
            sp.run(
                [
                    cc,
                    *flags,
                    "-shared",
                    "-I",
                    sysconfig.get_path("include"),
                    "-I",
                    work,
                    v.HERE / "items.c",
                    "-o",
                    folder / MODULE,
                ],
                check=True,
            )
            (folder / "syntax01.py").write_text(syntax)
    if prepare is not None:
        prepare(folder)
    return Path(shutil.copyfile(root / "nova01.py", folder / "nova01.py"))


def instrument(cc):
    if cc == "clang":
        cmd = [cc]
        if os.getenv("CLANG_SAN_RESOURCE"):
            cmd += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        cmd += ["-print-file-name=libclang_rt.asan-x86_64.so"]
    else:
        cmd = [cc, "-print-file-name=libasan.so"]
    lib = sp.check_output(cmd, text=True).strip()
    if not Path(lib).is_file():
        raise FileNotFoundError(lib)
    # The uninstrumented Python runtime has process-lifetime allocations.
    return dict(
        os.environ,
        LD_PRELOAD=lib,
        ASAN_OPTIONS="detect_leaks=0:abort_on_error=1",
        PYTHONMALLOC="malloc",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new", type=Path)
    parser.add_argument("--lexer", choices=("python", "gcc", "clang"), default="gcc")
    args = parser.parse_args()
    path = build(args.new, None if args.lexer == "python" else args.lexer)
    sp.run(
        [sys.executable, "-S", path, "--check", "--library", v.HERE / "lexer.nova"],
        check=True,
    )
    print(path)


if __name__ == "__main__":
    main()
