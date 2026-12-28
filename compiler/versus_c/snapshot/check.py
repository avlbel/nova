"""Look for a partially published aggregate, even when execution aborts."""
import argparse
from itertools import product
import mmap
import os
from pathlib import Path
import signal
import struct
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from compiler01 import Compiler

FLAGS = ["-std=c11", "-O3", "-march=native"]
CC = ("gcc", "clang")
WORDS = struct.Struct("=4Q")


def expected(op, a, b):
    rows = [[23, 31], [29, 11]]

    def result(status, out="", err=""):
        return status, out, err, tuple(rows[0] + rows[1])

    def trap(site, why="index out of range"):
        return result(-signal.SIGABRT, err=f"{site}: Nova trap: {why}\n")

    if op in (1, 2):  # touch writes before or after the read, according to source order
        if op == 2:
            rows[0][0] = 91
        if b > 1:
            return trap("15:26" if op == 1 else "24:45")
        leader, ident = rows[b][0], 17
        rows[0][0] = 91
    elif op == 3:
        if b == 0:
            return trap("28:33", "zero divisor")
        leader, ident = 100 // b, 2
    else:
        if b > 1:
            return trap("7:33" if op == 0 else "32:22")
        leader = rows[b][0]
        ident = 2 if op == 0 else rows[b][1]
    if a > 1:
        return trap(f"{[7, 15, 24, 28, 32][op]}:5")
    rows[a] = [ident, leader]
    return result(0, f"{leader}\n")


def verify(app, mem, fd):
    for case in product(range(5), range(3), range(3)):
        mem[:] = WORDS.pack(23, 31, 29, 11)
        p = sp.run([app, *map(str, case), str(fd)], pass_fds=(fd,), text=True,
                   capture_output=True, timeout=5)
        actual = p.returncode, p.stdout, p.stderr, WORDS.unpack(mem[:])
        target = expected(*case)
        if actual != target:
            raise ValueError((app, case, target, actual))
    return 45


def modules(d, kit, sanitize):
    src = HERE / "batch.nova"
    nova = [sys.executable, "-BS", ROOT / "nova01.py", "--library"]
    for mode, flags in (("c11", []), ("ranges", ["--opt-ranges"]), ("ir", ["--opt-ir"])):
        yield mode, sp.check_output([*nova, *flags, "--emit-c", src], text=True), []
    if kit:
        code = sp.check_output(["bash", kit / "c11.sh"], input=src.read_text(), text=True)
        yield "b4", code, []
    else:
        print("skipped B4 (pass --b4 KIT)")
    if sanitize:
        print("skipped LLVM (C instrumentation)")
        return
    obj = d / "batch.o"
    sp.run([*nova, "--backend", "llvm", "--object", "-o", obj, src], check=True)
    yield "llvm", "#define OBJECT\n", [obj]


def compile_app(d, cc, code, objects, sanitize):
    flags = FLAGS.copy()
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir=" + os.environ["CLANG_SAN_RESOURCE"]]
    app = d / "test"
    source = d / "test.c"
    source.write_text(code)
    sp.run([cc, *flags, source, *objects, "-o", app], check=True)
    if sanitize:
        names = sp.check_output(["nm", app])
        if not (b"__asan_report" in names and b"__ubsan_handle" in names):
            raise RuntimeError(f"No sanitizer hooks in {app}")
    return app


def stores():
    text = (HERE / "store.nova").read_text()
    yield "Birth", text
    yield "Local", text.replace("id: i + 1", "id: 1")
    yield "Index", text.replace("world.delete(h)\n        i = i + 1", "return 0")
    yield "Dense", (text.replace("Store<Row>(2)", "Store<Row>(n)")
                    .replace("let h = world.create", "world.create")
                    .replace("key: a", "key: i")
                    .replace("world.find(b)", "world.find(i)")
                    .replace("if world.has", "let h = world.find(i)\n        if world.has")
                    .replace("        world.delete(h)\n", ""))
    yield "Birth48", (text.replace("leader: Row?", "leader: Row?\n    other: Row?\n    y: usize")
                      .replace("world.find(b)", "world.find(b), other: world.find(a), y: i")
                      .replace(".leader) {", ".leader) || world.has(world.read(h).other) {"))


LOOP = """
int main(void) {
    for (size_t n = 0; n < 20; ++n)
        for (size_t a = 0; a < 2; ++a)
            for (size_t b = 0; b < 2; ++b) {
                if (fn_probe(n,a,b)) return 7;
                // fallback
            }
    return 0;
}
"""


def verify_stores(d, sanitize):
    total = 0
    for layout, text in stores():
        count = 0
        for mode in ("regular", "compact", "ranges"):
            compact = mode != "regular"
            c = Compiler(text, opt_ranges=mode == "ranges", compact=compact)
            code = c.build(True)
            plan = c.info["probe"].get("compact_store", {})
            slow = compact and layout != "Local"
            actual = plan.get("layout"), bool(plan.get("guards"))
            if actual != (layout if compact else None, slow):
                raise ValueError((layout, mode, plan))
            main = LOOP.replace("// fallback", "if (slow_probe(n,a,b)) return 9;") if slow else LOOP
            for cc in CC:
                app = compile_app(d, cc, "#define NOVA_CAP 32\n" + code + main, [], sanitize)
                p = sp.run([app], capture_output=True, timeout=5)
                if p.returncode or p.stdout or p.stderr:
                    raise ValueError((layout, mode, cc, p))
                count += 80 * (1 + slow)
        print("store", layout, count)
        total += count
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--b4", type=Path, help="directory with the owner kit")
    parser.add_argument("--sanitize", action="store_true", help="C outputs only, skip LLVM")
    opts = parser.parse_args()
    if opts.sanitize:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as f:
        d = Path(work)
        f.truncate(WORDS.size)
        total = 0
        driver = (HERE / "drive.c").read_text()
        with mmap.mmap(f.fileno(), WORDS.size) as mem:
            for mode, code, objs in modules(d, opts.b4, opts.sanitize):
                count = 0
                for cc in CC:
                    app = compile_app(d, cc, code + "\n" + driver, objs, opts.sanitize)
                    count += verify(app, mem, f.fileno())
                total += count
                print("array", mode, count)
        store_total = verify_stores(d, opts.sanitize)
        print("checked", total, store_total)


if __name__ == "__main__":
    main()
