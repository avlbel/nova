"""One C ABI driver and separate compilation of every implementation."""
from hashlib import sha256
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from check_zb import PACKAGE, ZIG_FLAGS, BLOOD_FLAGS
from prepare import HERE, emit, MODES, D78
from inputs import PROGRAMS, ROOT, WRAP

FLAGS = ["-O3", "-march=native"]
CCS = ("gcc", "clang")
FOREIGN = ("cpp", "rust", "goose", "safe", "fast", "blood", "zed")
REFS = ("c", "ready")


def digest(data):
    return sha256(data).hexdigest()


def stamp(*paths):
    return [digest(path.read_bytes()) for path in paths]


def environment():
    files = ("driver.c", "check_zb.py", "inputs.py", "prepare.py", "measure.py", "build.py",
             "../common.h", "../links.h", "zb.c", "../../compiler01.py", "../divcall/lower.py")
    tools = {}
    for tool in (*CCS, "g++", "rustc", "goose", "zig", "blood", "zedc"):
        tools[tool] = sp.check_output([tool, "version" if tool=="zig" else "--version"],
                                      stderr=sp.STDOUT, text=True).splitlines()[0]
    fields = Path("/proc/cpuinfo").read_text().split("\n\n")[0].splitlines()
    return dict(cpu=[s for s in fields if s.startswith(("model name", "flags"))],
                platform=platform.platform(), python=platform.python_version(),
                cpus=sorted(os.sched_getaffinity(0)), tools=tools, flags=FLAGS,
                sources={name: stamp(HERE/name)[0] for name in files},
                runtime=stamp(Path(os.environ["ZED_RT_ARCHIVE"]))[0])


def c_source(kind, mode):
    source = (HERE.parent/f"{kind}.c").read_text()
    if mode == "ready":
        # Reference only. Source is the existing hand-written C with two
        # named changes. No such string substitutions are used for Nova.
        a, b = ("r", "(r >> 15)") if kind == "world" else ("(r >> 3)", "(r >> 16)")
        original = f"a = {a} % w, b = {b} % w;"
        transformed = f"a = flow_mod({a}, w, m), b = flow_mod({b}, w, m);"
        assert source.count(original)==1 and source.count("bounds(n, r, w);")==1
        source = source.replace(original, transformed).replace(
            "bounds(n, r, w);", "bounds(n, r, w);\n    FlowScale m = flow_prepare(w);")
        source = source.replace('#include "common.h"', '#include "common.h"\n'+D78)
    return source


def targets():
    for cc in CCS:
        for task in PROGRAMS:
            for mode in MODES:
                yield cc, task, mode
        for kind in sorted(set(WRAP.values())):
            for mode in (*REFS, *(FOREIGN if cc=="gcc" else ())):
                yield cc, kind, mode


def assemble(dest, cc, task, mode):
    with TemporaryDirectory() as work:
        d = Path(work)
        result = build(d, cc, task, mode)
        shutil.move(d/"app", dest)
    return result


def build(d, cc, task, mode):
    def run(*cmd, env=None):
        call = sp.run(cmd, cwd=d, capture_output=True, env=env)
        if call.returncode:
            raise RuntimeError(cmd, call.stderr.decode(errors="replace")[-2000:],
                               call.stdout.decode(errors="replace")[-500:])

    def c_obj(src, obj, *extra):
        run(cc, "-std=c11", *FLAGS, "-I", d, "-I", HERE.parent,
            *extra, "-c", src, "-o", obj)

    host = []
    call = "fn_run"
    lib = ["lib.o"]
    emission = 0
    sources = []
    generated = []
    begin = perf_counter_ns()
    if mode in MODES:
        path = ROOT/PROGRAMS[task]
        sources = stamp(path)
        source = path.read_text()
        start = perf_counter_ns()
        body, groups = emit(source, mode)
        emission = perf_counter_ns()-start
        assert len(groups) == (0 if mode=="base" else (2 if task=="world" else 1))
        (d/"lib.c").write_text(body)
        generated = stamp(d/"lib.c")
        c_obj("lib.c", "lib.o")
        host.append("-DNOVA")
    elif mode in REFS:
        sources = stamp(HERE.parent/f"{task}.c")
        (d/"lib.c").write_text(c_source(task, mode))
        generated = stamp(d/"lib.c")
        c_obj("lib.c", "lib.o")
    elif mode in ("cpp", "rust", "goose"):
        suffix = "rs" if mode=="rust" else mode
        path = HERE.parent/f"workloads.{suffix}" if task=="world" else HERE/f"queue.{suffix}"
        sources = stamp(path)
        call = task
        if mode=="cpp":
            run("g++", "-std=c++17", *FLAGS, "-c", path, "-o", "lib.o")
            lib.append("-lstdc++")
        elif mode=="rust":
            run("rustc", "--edition=2021", "--crate-type=staticlib", "-Copt-level=3",
                "-Ctarget-cpu=native", path, "-o", "libr.a")
            lib = ["libr.a"]
        else:
            run("goose", "--standalone", "--header", "work.h", "-o", "work.c", path)
            generated = stamp(d/"work.c", d/"work.h")
            run(cc, *FLAGS, "-c", "work.c", "-o", "lib.o")
            host.append("-DGOOSE")
    elif mode=="zed":
        path = HERE/f"{task}.zed"
        sources = stamp(path)
        shutil.copyfile(path, d/"work.zed")
        run("zedc", "build", "work.zed", "--c-library", "--opt", "release", "-o", "libwork.a")
        generated = stamp(d/"work.h")
        host.append("-DZED")
        lib = ["libwork.a"]
    else:
        adapter = ["-DQUEUE"] if task=="queue" else []
        if mode=="blood":
            path = HERE/f"{task}.blood"
            shutil.copyfile(path, d/"lib.blood")
            (d/"package.blood").write_text(PACKAGE)
            run("git", "init", "-q")
            with TemporaryDirectory() as cache:
                run("blood", "build", "rows", *BLOOD_FLAGS,
                    env=dict(os.environ, BLOOD_CACHE_DIR=cache))
            generated = stamp(d/"out.h")
            lib = ["librows.a"]
            adapter.append("-DBLOOD")
            host.append("-DBLOOD")
        else:
            opt = {"fast":"ReleaseFast", "safe":"ReleaseSafe"}[mode]
            path = HERE/f"{task}.zig"
            run("zig", "build-obj", path, "-O", opt, *ZIG_FLAGS, "-femit-bin=lib.o", "--cache-dir", d/"cache")
        sources = stamp(path)
        c_obj(HERE/"zb.c", "zb.o", *adapter)
        lib.insert(0, "zb.o")
    object_ns = perf_counter_ns()-begin
    c_obj(HERE/"driver.c", "main.o", *host, "-DCALL="+call)
    run(cc, *FLAGS, "main.o", *lib, "-lm", "-ldl", "-pthread", "-o", "app")
    total = perf_counter_ns()-begin
    binary = (d/"app").read_bytes()
    text = int(sp.check_output(["size", d/"app"]).splitlines()[1].split()[0])
    divisions = {}
    if mode in (*MODES, *REFS):
        for symbol in ("fn_run", "slow_run"):
            asm = sp.check_output(["objdump", "-d", "--disassemble="+symbol, d/"app"], text=True)
            if f"<{symbol}>:" in asm:
                divisions[symbol] = len(re.findall(r"\bdiv[lq]?\s", asm))
    return dict(cc=cc, task=task, mode=mode, emit_ns=emission, object_ns=object_ns,
                total_ns=total, elf_bytes=len(binary), text_bytes=text, binary=digest(binary),
                sources=sources, generated=generated, divisions=divisions)
