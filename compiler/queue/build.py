import ctypes
from pathlib import Path
import subprocess as sp
import sys


def build(src, d, cap=None, *, compact=True):
    target = d / "q.so"
    nova = src.suffix == ".nova"
    if src.suffix == ".rs":
        sp.run(["rustc", "--edition=2021", "-O", "-C", "target-cpu=native",
                "--crate-type=cdylib", src, "-o", target], check=True)
    else:
        if nova:
            c = d / "q.c"
            sp.run([sys.executable, Path(__file__).resolve().parents[1]/"nova01.py",
                    "--library", "--opt-ranges", *([] if compact else ["--no-compact"]),
                    "--emit-c", src, "-o", c], check=True)
            src = c
        options = [f"-DNOVA_CAP={cap}"] if cap else []
        sp.run(["cc", "-std=c11", "-O3", "-march=native", "-shared", "-fPIC",
                *options, src, "-o", target], check=True)
    lib = ctypes.CDLL(str(target))
    f = lib.fn_run if nova else lib.run
    f.argtypes = [ctypes.c_size_t]*3
    f.restype = ctypes.c_size_t
    return f
