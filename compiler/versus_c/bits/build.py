"""Compile and validate the application entry points before recording timings."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
from time import perf_counter_ns

from versus_c.bits.kernels import MODES, generated, source, tasks

HERE = Path(__file__).resolve().parent
FLAGS = ["-O3", "-march=native"]
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
RUST = ["--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native", "--crate-type=staticlib"]
GO = ["build", "-buildmode=c-archive"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(path, mode, sanitize=False, *, cc="cc", flags=FLAGS,
          text=None, lower=generated, single=False):
    path.mkdir()
    flags = [*flags, *(SAN if sanitize else ())]
    if sanitize and mode in ("rust", "go"):
        raise ValueError("foreign libraries not instrumented")

    def run(*cmd):
        sp.run(cmd, check=True, cwd=path, timeout=120)

    start = perf_counter_ns()
    text = source(mode) if text is None else text
    driver = [cc, *flags, "-std=c11", "-c", HERE/"driver.c", "-o", "driver.o"]
    if single:
        driver.append("-DPLAIN")
    extra = []
    kernel = text
    if mode == "goose":
        (path/"work.goose").write_text(text)
        run("goose", "--standalone", "--header", "generated.h", "-o", "work.c", "work.goose")
        run(*driver, "-DGOOSE", "-I.")
        run(cc, *flags, "-c", "work.c", "-o", "work.o")
        extra = ["-ldl", "-lm", "-lpthread"]
    else:
        run(*driver, *(["-DPLAIN"] if mode == "plain" else []))
        if mode in ("rust", "go"):
            if mode == "rust":
                (path/"work.rs").write_text(text)
                run("rustc", *RUST, "work.rs", "-o", "work.a")
            else:
                (path/"work.go").write_text(text)
                run("go", *GO, "-o", "work.a", "work.go")
            extra = ["-ldl", "-lpthread", "-lm"]
        else:
            if mode in ("auto", "portable", "plain", "swar"):
                kernel = lower(mode, text)
            (path/"work.c").write_text(kernel)
            if mode == "cpp":
                cc = "g++" if cc == "cc" else "clang++"
                run(cc, *flags, "-std=c++20", "-x", "c++", "-c", "work.c", "-o", "work.o")
            else:
                run(cc, *flags, "-std=c11", "-c", "work.c", "-o", "work.o")
    obj = "work.a" if mode in ("rust", "go") else "work.o"
    run(cc, *flags, "driver.o", obj, *extra, "-o", "app")
    elapsed = perf_counter_ns()-start
    exe = path/"app"
    return dict(mode=mode, ns=elapsed, size=exe.stat().st_size,
                source=sha256(text.encode()).hexdigest(), driver=digest(HERE/"driver.c"),
                lowered=digest(path/"work.c") if (path/"work.c").exists() else "",
                binary=digest(exe))


def invoke(exe, op, n, reps, data):
    with data.open("rb") as f:
        proc = sp.run([exe, str(op), str(n), str(reps)], stdin=f, cwd=exe.parent,
                      env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"), check=True,
                      stdout=sp.PIPE, timeout=45)
    ns, peak = map(int, proc.stdout.split())
    assert ns > 0 and peak > 0
    return ns, peak
