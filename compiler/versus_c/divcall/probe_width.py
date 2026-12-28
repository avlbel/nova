"""Exercise the standard compact C emitter. Counterfactual b=0 is a negative control."""
from pathlib import Path
from itertools import product
import os, re, runpy, signal, subprocess as sp
from tempfile import TemporaryDirectory
from same import corpus, issue
from lower import Compiler, HERE

DRIVER = """
int main(int argc, char **argv) {
    if (argc != 4 || sizeof(size_t) != 8) return 2;
    size_t n = strtoull(argv[1], NULL, 10), seed = strtoull(argv[2], NULL, 10);
    size_t width = strtoull(argv[3], NULL, 10);
    printf("%zu\\n", fn_run(n, seed, width));
}
"""
queue = runpy.run_path(str(HERE.parents[1]/"queue/oracle.py"))["model"]
world = runpy.run_path(str(HERE.parents[1]/"generalization/oracle.py"))["model"]
checks = {
    "compiler/queue/base/queue.nova": (25,23,0),
    "compiler/queue/control/queue.nova": (39,37,10),
    "compiler/queue/solutions/nova1/queue.nova": (28,26,10),
    "compiler/generalization/world.nova": (16,15,25),
}
inputs = [(0,0,0), (0,2**64-1,0), (1,0,0), (1,2**64-1,0)]
inputs += list(product((1,2,7,32), (0,1,42), (1,2,3,7,64)))

def trial(src, app, path, text, cc, san):
    zero, overflow, _ = checks[path]
    code, _, compiler = issue(lambda t: Compiler(t, compact=True), text)
    assert compiler
    src.write_text(code+DRIVER, encoding="utf-8")
    flags = ["-std=c11", "-O2"]
    if san:
        flags += ["-fsanitize=address,undefined","-fno-sanitize-recover=all","-no-pie"]
        if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir="+os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, *flags, src, "-o", app], check=True)
    if san:
        names = sp.check_output(["nm", app])
        assert b"__asan_report" in names and b"__ubsan_handle" in names
    wrong = []
    for n, seed, width in inputs:
        p = sp.run([app, str(n), str(seed), str(width)], capture_output=True,
                   env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        if n and not width:
            site = f"{overflow}:14" if seed else f"{zero}:17"
            why = "overflow" if seed else "zero divisor"
            assert (p.returncode, p.stdout, p.stderr) == (
                -signal.SIGABRT, b"", f"{site}: Nova trap: {why}\n".encode())
        else:
            assert p.returncode == 0 and not p.stderr
            value = (world("world", n, seed, width) if path.endswith("world.nova")
                     else queue(n, seed, width, legacy="/base/" in path))
            if p.stdout != f"{value}\n".encode():
                assert p.stdout == f"{int(p.stdout)}\n".encode() and width > 1
                wrong.append((n, seed, width, value, int(p.stdout)))
    return wrong


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    done = 0
    with TemporaryDirectory() as work:
        src, app = Path(work)/"test.c", Path(work)/"test"
        for path, text in corpus():
            if path not in checks:
                continue
            changed, count = re.subn(r"let b = (r / \d+ % width)", r"let b = (\1) % 1", text)
            assert count == 1
            for variant in (text, changed):
                runs = [trial(src, app, path, variant, cc, san)
                        for cc, san in product(("gcc", "clang"), (False, True))]
                assert all(row == runs[0] for row in runs)
                assert len(runs[0]) == (0 if variant == text else checks[path][2])
                print(path, "original" if variant == text else "b=0", len(runs[0]), runs[0][:1])
                done += len(inputs)*len(runs)
    assert done == 2048
    print("checked", done)
