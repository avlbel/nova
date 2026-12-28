"""Audit the new B4 borrow checks inside instrumented owner commands."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

import historical_borrow
import nested_borrow
import nested_errors

HERE = Path(__file__).resolve().parent


def verify(work, kit, cc):
    sp.run(["bash", "-euc", 'source ./owner_sources.sh; owner_sources "$1"', "sources", work],
           cwd=HERE, check=True, timeout=30)
    for name in ("native_check_driver.c", "emit_driver.c", "series_check.c", "bridge.c",
                 "probe_arrays.h", "emit_diagnostics.h"):
        shutil.copyfile(HERE / name, work / name)
    flags = ["-std=c11", "-O1", "-fno-omit-frame-pointer", "-no-pie",
             "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    prefix = (work / "prefix.h").read_bytes()
    assert prefix == (kit / "prefix.h").read_bytes()

    def issue(module, compiler):
        data = (work / (module + ".nova")).read_bytes()
        p = sp.run([compiler, "--diagnostics=json"], input=data, capture_output=True, timeout=45)
        assert not p.returncode and not p.stderr and p.stdout, (compiler, p.stderr)
        return prefix + p.stdout

    def build(target, driver, *options):
        sp.run([cc, *flags, *options, driver, "-o", target], cwd=work, check=True, timeout=180)
        symbols = sp.check_output(["nm", work / target])
        assert b"__asan_init" in symbols and b"__ubsan_handle_" in symbols

    for module in ("generator", "check"):
        code = issue(module, kit / "emit")
        (work / "lexer.c").write_bytes(code)
        if module == "generator":
            build("emit", "emit_driver.c", "-DEMIT_MODE=13", "-DEMIT_RECORDS=1", "-I", ".")
        else:
            build("check", "native_check_driver.c", "-pedantic-errors")
            build("check-series", "series_check.c", "-pedantic-errors", "-DB4_LOCAL_SCRATCH", "-DB4_BRIEF")
        assert issue(module, work / "emit") == code

    nested_borrow.audit(work, work, kit)
    nested_errors.audit(work, work, False)
    historical_borrow.audit(work / "cases", work, kit, True)


if __name__ == "__main__":
    args = ArgumentParser()
    args.add_argument("owner", type=Path)
    args.add_argument("--cc", choices=("gcc", "clang"), required=True)
    opt = args.parse_args()
    if not __debug__:
        args.error("keep assertions")
    os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with TemporaryDirectory() as work:
        verify(Path(work), opt.owner.resolve(strict=True), opt.cc)
