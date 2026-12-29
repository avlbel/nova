"""Проверка remove/truncate B4, двух путей Python → C11 и модели на Linux x86-64."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import re
import resource
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

COMPILER = Path(__file__).resolve().parents[1]
LLVM = COMPILER / "versus_c" / "llvm01"
# Запуск отдельным процессом. Для resize_check нужен соседний verify.py.
sys.path.insert(0, str(LLVM))
import resize_check
from owner_cases import Case


MAIN = b"\nint main(void){return fn_main();}\n"
EMPTY = b"""
static int empty(void) {
    NStack *s = LANES;
    for (size_t i = 0; i < sizeof LANES / sizeof *s; ++i)
        if (s[i].top || s[i].depth) return 0;
    return 1;
}
"""
REPEAT = EMPTY + b"""
int main(void) {
    for (int i = 0; i < 3; ++i) {
        int status = fn_main();
        if (status) return status;
        if (!empty()) return 101;
    }
    return 0;
}
"""


def examples():
    for path, cap, site in (
        (COMPILER / "examples/v01/scores.nova", 3, "19:5"),
        (LLVM / "stack_loop.nova", 4096, "19:9"),
        (LLVM / "owner.nova", 3, "20:5"),
        (LLVM / "resize.nova", 2, "2:5"),
    ):
        src = path.read_text()
        yield Case(path.stem, src, cap)
        yield Case(path.stem + "-small", src, cap - 1, trap=(site, "stack capacity"))


def compact():
    work = (COMPILER / "bench01/work.nova").read_text()
    assert work.count("fn compact(") == 1
    start = work.index("fn compact(")
    src = work[start:work.index("\n}\n", start) + 3]
    rows, sums = [], []
    for n in (0, 1, 2, 250, 251, 252, 512):
        for seed in (0, 1, 250, 251, 2**32 + 3, 2**64 - 512):
            values = ((seed + i) % 251 for i in range(n))
            sums.append(sum(x for x in values if not x % 2))
            rows.append(f"{{{n}, {seed}ULL}}")
    driver = EMPTY + b"""
int main(void) {
    const size_t args[][2] = {
""" + ",\n".join(rows).encode() + b"""
    };
    for (size_t i = 0; i < sizeof args / sizeof *args; ++i) {
        printf("%zu\\n", fn_compact(args[i][0], args[i][1]));
        if (!empty()) return 101;
    }
    return 0;
}
"""
    yield Case("compact", src, 512), driver, "".join(f"{n}\n" for n in sums).encode()
    small = b"\nint main(void){(void)fn_compact(512,250);return 0;}\n"
    yield Case("compact-small", src, 511, trap=("5:9", "stack capacity")), small, b""


def sources(kit, root, src):
    raw = src.encode()
    path = root / "probe.nova"
    path.write_bytes(raw)
    for name, cmd in (
        ("b4", ["bash", kit / "c11.sh", "--diagnostics=json"]),
        ("python", [sys.executable, "-BS", COMPILER / "nova01.py", "--library", "--emit-c", path]),
        ("ir", [sys.executable, "-BS", COMPILER / "nova01.py", "--library", "--emit-c", "--opt-ir", path]),
    ):
        p = sp.run(cmd, input=raw, capture_output=True, timeout=30)
        assert not p.returncode and not p.stderr and p.stdout, (cmd, p.returncode, p.stderr)
        yield name, p.stdout


def unit(code, driver):
    if b"LANES" in driver:
        # --opt-ir сужает элементы compact до байта, имя стека меняется.
        lanes, = re.findall(rb"^static NStack (lanes_\w+)\[", code, re.M)
        driver = driver.replace(b"LANES", lanes)
    return code + driver


def build(root, cc, cap, static, san, source):
    exe, obj = root / "probe", root / "probe.o"
    flags = [cc, "-std=c11", "-pedantic-errors", f"-DNOVA_CAP={cap}"]
    if static:
        flags.append("-DNOVA_STATIC_STACKS")
    if san:
        flags += ["-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                  "-fno-omit-frame-pointer"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        sp.run([*flags, "-c", "-x", "c", "-", "-o", obj], check=True, input=source, timeout=60)
        # В Clang рантайм может компоноваться статически. Проверяем именно объект.
        refs = sp.check_output(["nm", "-u", obj], timeout=10)
        assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs, refs
        sp.run([*flags, "-no-pie", obj, "-o", exe], check=True, timeout=60)
    else:
        sp.run([*flags, "-O2", "-x", "c", "-", "-o", exe], check=True, input=source, timeout=60)
    return exe


def check(args, root, group, programs):
    counts, digest = Counter(), sha256()
    for c, main, out in programs:
        want = (c.result, out, b"")
        if c.trap:
            site, reason = c.trap
            want = (-signal.SIGABRT, b"", f"{site}: Nova trap: {reason}\n".encode())
        drivers = [("trap" if c.trap else "ok", main)]
        if main == MAIN and not c.trap and not c.label.startswith("seq-"):
            drivers.append(("repeat", REPEAT))
        digest.update(sha256(c.source.encode()).digest())
        digest.update(f"{c.label}/{c.capacity}/{want!r}".encode())
        for name, code in sources(args.kit, root, c.source):
            digest.update(sha256(code).digest())
            for static in (False, True):
                for kind, driver in drivers:
                    tag = group, c.label, c.capacity, name, static, kind
                    try:
                        exe = build(root, args.cc, c.capacity, static, args.sanitize, unit(code, driver))
                        p = sp.run([exe], capture_output=True, timeout=10)
                        actual = p.returncode, p.stdout, p.stderr
                        assert actual == want, (actual, want)
                    except Exception:
                        print("failed", tag, file=sys.stderr)
                        raise
                    counts[kind] += 1
    print(group, dict(sorted(counts.items())), "sha256", digest.hexdigest(), flush=True)


def run():
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("kit", type=Path)
    opt.add_argument("--cc", required=True, choices=["gcc", "clang"])
    opt.add_argument("--sanitize", action="store_true", help="ASan и UBSan на направленных случаях")
    args = opt.parse_args()
    if not __debug__:
        opt.error("запускайте без -O")
    args.kit = args.kit.resolve()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if args.sanitize:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=1:halt_on_error=1"
        os.environ["UBSAN_OPTIONS"] = "halt_on_error=1"
        print("nm -u ASan+UBSan", os.environ["ASAN_OPTIONS"], flush=True)
    count = 0 if args.sanitize else 128
    cases = list(resize_check.cases(count))
    assert len(cases) == len({c.label for c in cases}) == 18 + count
    assert sum(c.trap is not None for c in cases) == 13
    print(args.cc, "b4 python ir / mmap static / resize", len(cases), flush=True)
    with TemporaryDirectory() as work:
        root = Path(work)
        check(args, root, "examples", ((c, MAIN, b"") for c in examples()))
        check(args, root, "compact", compact())
        check(args, root, "resize", ((c, MAIN, b"") for c in cases))


if __name__ == "__main__":
    run()
