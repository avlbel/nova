"""Run the original array-boundary client against all four emitted modules in block zero."""
import importlib.util
import os
from pathlib import Path
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from speed import ARMS, bench, inputs, unit
from wallet_lab import CHECK_ENV, FAST, SAN


def client():
    # forms/ also contains a boundary.py, with a different ABI.
    spec = importlib.util.spec_from_file_location("loop_boundary",bench.HOME/"boundary.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.MAIN


def run(root, text, cc, san):
    (root/"solution.c").write_text(text+client())
    flags = [*SAN,"-no-pie"] if san else FAST
    if san and cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags = ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"], *flags]
    sp.run([cc,"-std=c11","-DNOVA_CAP=16384",*flags,"solution.c","-o","run"],
           cwd=root,check=True)
    if san:
        syms = sp.check_output(["nm","run"],cwd=root)
        assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms
    history = []
    for arg in ([],["0"],["1"],["2"],["3"]):
        p = sp.run([root/"run",*arg],cwd=root,capture_output=True,env=CHECK_ENV,timeout=10)
        assert not p.stdout
        if arg:
            assert p.returncode==-signal.SIGABRT and p.stderr.endswith(b"Nova trap: index out of range\n")
        else:
            assert p.returncode == 0 and not p.stderr
        history.append(p.stderr.decode().strip())
    assert history[1] == history[3] and history[2] == history[4] and history[1]!=history[2]
    return history


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files = inputs()
    expected = None
    with TemporaryDirectory() as work:
        for name in ARMS:
            text,_ = unit("batch",files,0,name)
            for cc in ("gcc","clang"):
                for san in (False,True):
                    res = run(Path(work), text, cc, san)
                    if expected is None:
                        expected = res
                    assert res == expected
                    print(name,cc,san,*res[1:3],flush=True)
