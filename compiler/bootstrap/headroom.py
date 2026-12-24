"""Separate B4 input, expression and output limits on an actual kit."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import tempfile

import driver_check as dc
import emit_check
from subset import Compiler

HERE = Path(__file__).resolve().parent
LIMIT = 131072
MAXIMUM = LIMIT * 32 + 256


def repeated(atom, rows, width=100):
    line = "x=x" + ("+" + atom) * width + "\n"
    return ("fn f(a:usize)->usize{var x=a\n" + line * rows + "return x}").encode()


def wrapped(kit, src, cap, code=0):
    p = sp.run(
        ["bash", kit / "c11.sh", dc.FLAG, f"--capacity={cap}"],
        input=src,
        capture_output=True,
        timeout=30,
    )
    assert p.returncode == code
    if code:
        assert not p.stdout
        return dc.decode(src, p.stderr)["code"]
    assert not p.stderr
    return p.stdout


def boundary(kit, src, name, fits):
    exe = kit / "emit"
    result = dc.invoke(exe, src, dc.FLAG)
    status, out, error = dc.invoke(exe, src, dc.FLAG, str(MAXIMUM))
    assert not status and out and not error
    length = len(out)
    assert fits == (length <= 32 * len(src) + 256)
    if fits:
        assert result == (0, out, b"")
    else:
        assert result[0] == 2 and dc.decode(src, result[2])["code"] == "B4_EMIT"
    assert wrapped(kit, src, length - 1, 2) == "B4_EMIT"
    unit = wrapped(kit, src, length)
    assert unit == (kit / "prefix.h").read_bytes() + out
    assert wrapped(kit, src, MAXIMUM) == unit
    print(
        name, len(src), 32 * len(src) + 256, length, sha256(out).hexdigest(), flush=True
    )
    return unit


def execute(root, flags, src, code, atom, rows):
    reference = Compiler(src.decode()).build(library=True).encode()
    for c in (code, reference):
        path, exe = root / "case.c", root / "case"
        path.write_bytes(
            c
            + b"""
int main(int argc, char **argv){
    size_t input = (size_t)strtoull(argv[1], NULL, 10);
    printf("%zu\\n", fn_f(input));
    return 0;
}
"""
        )
        sp.run([*flags, path, "-o", exe], check=True, timeout=600)
        limit = 2**64 - 1
        exact = limit - rows * 100 if atom == "1" else limit // (rows * 100 + 1)
        for arg in (0, 1, 7, exact, exact + 1, limit - 1, limit):
            p = sp.run([exe, str(arg)], capture_output=True, timeout=10)
            delta = 1 if atom == "1" else arg
            value = arg + rows * 100 * delta
            if value <= limit:
                expected = 0, f"{value}\n".encode(), b""
            else:
                line = 2 + (limit - arg) // (delta * 100)
                expected = (
                    -signal.SIGABRT,
                    b"",
                    f"{line}:3: Nova trap: overflow\n".encode(),
                )
            assert (p.returncode, p.stdout, p.stderr) == expected, (arg, p, expected)


def memory(root, kit, generator, cc):
    # Instrument the private host, leaving the generator and all sizes unchanged.
    driver = (HERE / "probe_arrays.h").read_text()
    mark = "    void *p = calloc("
    assert driver.count(mark) == 1
    driver = driver.replace(
        mark, '    fprintf(stderr,"%zu %zu\\n",count?count:1,width);\n' + mark
    )
    (root / "probe_arrays.h").write_text(driver)
    for name in ("bridge.c", "emit_driver.c", "emit_diagnostics.h"):
        (root / name).write_bytes((HERE / name).read_bytes())
    (root / "lexer.c").write_bytes(wrapped(kit, generator, MAXIMUM))
    exe = root / "record"
    sp.run(
        [
            cc,
            "-O2",
            "-fPIC",
            "-std=c11",
            "-DEMIT_RECORDS=1",
            "-DEMIT_MODE=13",
            root / "emit_driver.c",
            "-o",
            exe,
        ],
        check=True,
        timeout=120,
    )
    for name, src in (
        ("generator", generator),
        ("dense", b"?" * LIMIT),
        ("space", b" " * LIMIT),
        ("assign", repeated("a", 16000, 1)),
    ):
        p = sp.run([exe], input=src, capture_output=True, timeout=30)
        assert dc.invoke(kit / "emit", src) == (p.returncode, p.stdout, b"")
        sizes = [tuple(map(int, row.split())) for row in p.stderr.splitlines()]
        assert len(sizes) == (16 if name == "dense" else 19), sizes
        assert sizes[0][0] == len(src) + 2 and sizes[15] == (32 * len(src) + 256, 8)
        print(
            "allocated",
            name,
            len(src),
            sizes[1][0],
            sizes[15][0] * 8,
            sum(n * width for n, width in sizes),
        )


def run(root, kit, cc, sanitize):
    flags = [cc, "-std=c11", "-O2", "-pedantic-errors"]
    if sanitize:
        flags.extend(
            [
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-fno-omit-frame-pointer",
                "-no-pie",
            ]
        )
        resource_dir = os.getenv("CLANG_SAN_RESOURCE")
        if cc == "clang" and resource_dir:
            flags.extend(["-resource-dir", resource_dir])
    exe = kit / "emit"
    generator = emit_check.program().encode()
    full = generator.ljust(LIMIT)
    assert len(full) == LIMIT
    assert dc.invoke(exe, generator) == dc.invoke(exe, full)
    assert dc.refusal(exe, full + b" ")["reason"] == "size"
    boundary(kit, generator, "generator", True)
    boundary(kit, repeated("a", 16000, 1), "assign", True)
    assert dc.refusal(exe, repeated("a", 1, 128), str(MAXIMUM))["code"] == "B4_PROFILE"
    for atom in ("1", "a"):
        for rows in range(1, 51):
            src = repeated(atom, rows)
            status, _, error = dc.invoke(exe, src, dc.FLAG)
            if status:
                assert dc.decode(src, error)["code"] == "B4_EMIT"
                break
        else:
            raise AssertionError("no output boundary")
        print("first", atom, rows)
        boundary(kit, repeated(atom, rows - 1), "previous", True)
        unit = boundary(kit, src, "refused", False)
        execute(root, flags, src, unit, atom, rows)
    if not sanitize:
        memory(root, kit, generator, cc)
    print("ok", cc, "examples instrumented" if sanitize else "ordinary")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.kit, args.cc, args.sanitize)
