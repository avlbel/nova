"""Emit Linux x86-64 objects and executables without an external C driver."""

import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import sys
import tempfile

LIB = Path("/usr/lib/x86_64-linux-gnu")
LOADER = "/lib64/ld-linux-x86-64.so.2"


def target():
    if (
        sys.platform != "linux"
        or platform.machine() != "x86_64"
        or sys.maxsize != 2**63 - 1
    ):
        raise ValueError("the LLVM pilot supports Linux x86-64 LP64 only")


def linker():
    path = os.environ.get("LLD") or shutil.which("ld.lld")
    if not path or not Path(path).is_absolute():
        raise ValueError("set LLD to the absolute path of ld.lld")
    # Keep the symlink name. LLD selects its driver from argv[0].
    return path


def link(obj, output, *extra_objects):
    target()
    for path in (
        LIB / "Scrt1.o",
        LIB / "crti.o",
        LIB / "crtn.o",
        LIB / "libc.so",
        Path(LOADER),
    ):
        if not path.is_file():
            raise ValueError(f"missing Linux startup dependency {path}")
    sp.run(
        [
            linker(),
            "--threads=1",
            "-pie",
            "--dynamic-linker",
            LOADER,
            "--eh-frame-hdr",
            "--build-id",
            "-z",
            "relro",
            "-z",
            "now",
            "-z",
            "noexecstack",
            LIB / "Scrt1.o",
            LIB / "crti.o",
            obj,
            *extra_objects,
            "-L" + str(LIB),
            "-lc",
            LIB / "crtn.o",
            "-o",
            output,
        ],
        check=True,
    )


LIBRARIES = ("libLLVM.so.19.1", "libLLVM-19.so", "libLLVM-17.so")


def write_object(ir, path):
    from llvm_native import write_object as emit

    # ctypes.util.find_library may call external compiler drivers.
    emit(ir, path, names=LIBRARIES)


def publish(ir, output, *, emit_llvm=False, object_only=False, object_writer=None):
    """Keep the previous output intact until every requested stage succeeds."""
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "result"
        if emit_llvm:
            path.write_text(ir)
        elif object_only:
            (object_writer or write_object)(ir, path)
        else:
            obj = Path(tmp) / "work.o"
            write_object(ir, obj)
            link(obj, path)
        path.replace(output)
