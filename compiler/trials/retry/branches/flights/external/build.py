"""External controls. Use the same C driver, separate compilation units, no LTO."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
DRIVER = HERE.parent / "driver.c"
names = ("cpp", "rust", "goose", "zigSafe", "zigFast", "blood", "go", "zed")


def build(dest: Path, name: str, cc: str, *, check=False, san=False) -> Path:
    """Return dest/exec. Zed also needs dest/libcells.so at run time."""
    dest = dest.resolve()
    exe = dest / "exec"
    assert name in names and cc in ("gcc", "clang") and not exe.exists()
    assert not san or name in ("cpp", "goose")
    flags = ["-O3", "-march=native"]
    defs = ["-DCHECK_ROWS"] if check else []
    link = ["-lm", "-ldl", "-pthread"]
    if san:
        flags = ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                 "-fno-sanitize-recover=all", "-fno-pie"]
        link += ["-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]

    with TemporaryDirectory(dir=dest) as tmp:
        wd = Path(tmp)
        env = dict(os.environ, TMPDIR=tmp)
        parts = []

        def run(*cmd):
            p = sp.run(cmd, cwd=wd, env=env, capture_output=True, timeout=180)
            if p.returncode:
                raise RuntimeError(cmd, p.returncode, p.stdout[-500:], p.stderr[-2000:])
            return p.stdout

        def copy(file):
            shutil.copyfile(HERE / file, wd / file)

        def adapter(file):
            run(cc, "-std=c11", *flags, "-I.", "-I", HERE.parent,
                "-c", HERE / file, "-o", "adapter.o")
            parts.append("adapter.o")

        if name == "cpp":
            cxx = "g++" if cc == "gcc" else "clang++"
            run(cxx, "-std=c++20", *flags, "-c", HERE / "flight.cpp", "-o", "flight.o")
            parts.append("flight.o")
            link.append("-lstdc++")
        elif name == "rust":
            copy("flight.rs")
            run("rustc", "--edition=2021", "-O", "-C", "target-cpu=native",
                "--crate-type=staticlib", "flight.rs", "-o", "core.a")
            parts.append("core.a")
        elif name.startswith("zig"):
            copy("flight.zig")
            run("zig", "build-obj", "flight.zig", "-O", "Release" + name[3:], "-lc",
                "-fPIC", "-fstrip", "-fllvm", "-femit-bin=flight.o", "--cache-dir", "cache")
            parts.append("flight.o")
        elif name == "goose":
            copy("flight.goose")
            run("goose", "--offline", "--standalone", "--header", "go.h",
                "-o", "go.c", "flight.goose")
            adapter("goose.c")
            defs.append("-DGOOSE")
        elif name == "blood":
            # Give the fixture its own package root and keep cache files outside it.
            wd = Path(tmp) / "fixture"
            (wd / ".git").mkdir(parents=True)
            env.update(HOME=tmp, BLOOD_CACHE_DIR=str(Path(tmp) / "cache"))
            copy("package.blood")
            copy("lib.blood")
            run("blood", "build", "fixture", "--release", "--emit", "staticlib",
                "--emit-header", "out.h", "-o", "core.a")
            adapter("blood.c")
            parts.append("core.a")
            defs.append("-DBLOOD")
        elif name == "go":
            copy("flight.go")
            shutil.copyfile(HERE.parent / "flight.h", wd / "flight.h")
            env.update(CC=cc, CGO_ENABLED="1", GOTOOLCHAIN="local", GOAMD64="v1")
            run("go", "build", "-trimpath", "-buildmode=c-archive", "-o", "go_report.a",
                "flight.go")
            adapter("go_adapter.c")
            parts.append("go_report.a")
        elif name == "zed":
            env.update(HOME=tmp)
            copy("report.zed")
            run("zedc", "build", "--c-library", "--opt", "release", "report.zed",
                "-o", "core.a")
            abi = json.loads((wd / "report.abi.json").read_text())
            assert abi["version"] == "0.9.0" and not abi["uses_arena"]
            adapter("zed.c")
            parts.append("core.a")
            run(cc, "-std=c11", *flags, "-shared", "-fPIC", HERE / "cells.c",
                "-o", dest / "libcells.so")
            link.append("-Wl,-rpath,$ORIGIN")
        run(cc, "-std=c11", *flags, *defs, "-I.", "-c", DRIVER, "-o", "driver.o")
        if san:
            for obj in (parts[0], "driver.o"):
                symbols = run("nm", "-u", obj)
                assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        if check and name in ("blood", "zigSafe"):
            run(cc, "-std=c11", *flags, *defs, "-I.", HERE / "probe.c", *parts, *link,
                "-o", "probe")
            if name == "blood":
                run("./probe")
            else:
                p = sp.run(["./probe"], cwd=wd, env=env, capture_output=True, timeout=30)
                assert p.returncode == -signal.SIGILL, p.returncode
        run(cc, *flags, "driver.o", *parts, *link, "-o", exe)
        return exe
