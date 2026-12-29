"""One Linux executable per (source, revision), unchanged public compiler."""
from pathlib import Path
import os
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from time import monotonic_ns

from cards import COMPILER, HERE, config, digest
from truth import FIELDS

NATIVE = HERE / "native"
BASE = {"W": ("inplace", "value"), "Q": ("direct", "slots")}
OTHERS = ("cpp", "rust", "goose", "zigSafe", "zigFast", "blood")
SAN = ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
       "-fno-sanitize-recover=all", "-fno-pie"]
FAST = ["-O3", "-march=native"]
CHECK_ENV = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                 UBSAN_OPTIONS="halt_on_error=1")


def adapter(task, nova=False):
    if task == "Q":
        fn = "fn_run" if nova else "run"
        return f"size_t trial(size_t n,size_t seed,size_t width){{ return {fn}(n,seed,width); }}\n"
    init, call, prefix = (("S_Wallet s = fn_start", "s = fn_apply_event(s", "f_") if nova
                          else ("Wallet s = start", "event(&s", ""))
    write = "".join(f"    out[{i}] = s.{prefix}{key};\n" for i, key in enumerate(FIELDS))
    return f"""void trial(size_t initial, size_t count, const size_t *ops, size_t *out) {{
    {init}(initial);
    for (size_t i = 0; i < count; ++i) {call},ops[2*i],ops[2*i+1]);
{write}}}
"""


def rust_adapter(task):
    if task == "Q":
        return '#[no_mangle]\npub extern "C" fn trial(n: usize, seed: usize, width: usize) -> usize { run(n,seed,width) }\n'
    values = ", ".join("s."+key for key in FIELDS)
    return f"""#[no_mangle]
pub unsafe extern "C" fn trial(initial: usize, count: usize, ops: *const usize, out: *mut usize) {{
    let mut s = start(initial);
    for i in 0..count {{
        event(&mut s,*ops.add(2*i),*ops.add(2*i+1));
    }}
    let fields = [{values}];
    std::ptr::copy_nonoverlapping(fields.as_ptr(),out,fields.len());
}}
"""


def template(file, task, params, blood=False):
    code = (NATIVE / file).read_text()
    for (name, value), old in zip(params, config(task, -1)):
        before, after = ((name, str(value)) if blood else
                         (f"const {name} = {old};", f"const {name} = {value};"))
        assert code.count(before) == 1
        code = code.replace(before, after)
    return code


def build(dest, task, block, variant, raw=None, san=False):
    assert not dest.exists() and dest.is_absolute()
    assert variant in BASE[task] + OTHERS + ("nova",)
    assert (variant == "nova") == (raw is not None)
    if san:
        assert variant in BASE[task] + ("nova", "cpp", "goose")
    name = "wallet" if task == "W" else "queue"
    params = list(zip(("TTL", "DAILY") if task == "W" else ("SELECTOR", "MULT"), config(task, block)))
    flags = SAN if san else FAST
    cpp = variant == "cpp"
    cc = "g++" if cpp else "gcc"
    defs = ["-DWALLET"] if task == "W" else []
    driver = (HERE / "driver.c").read_bytes()
    with TemporaryDirectory(dir=dest.parent) as tmp:
        root = wd = Path(tmp)
        env = os.environ.copy()
        calls = []

        def run(*cmd):
            start = monotonic_ns()
            p = sp.run(cmd, cwd=wd, env=env, stdout=sp.PIPE, stderr=sp.PIPE, timeout=90)
            calls.append(monotonic_ns() - start)
            if p.returncode:
                raise RuntimeError(cmd, p.returncode, p.stdout[-1000:], p.stderr[-3000:])
            return p.stdout

        libs = []
        obj = "solution.o"
        src = "solution.cpp" if cpp else "solution.c"
        gen = 0
        if variant == "nova":
            (wd / "solution.nova").write_bytes(raw)
            run("python3", "-BS", str(COMPILER / "nova01.py"), "--library", "--opt-ranges",
                "--emit-c", "solution.nova", "-o", src)
            gen = calls[-1]
            solution = (wd / src).read_text() + "\n" + adapter(task, True)
            flags = [*flags, "-DNOVA_CAP=16384"]
        elif variant == "rust":
            solution = "".join(f"const {key}: usize = {v};\n" for key, v in params)
            solution += (NATIVE / (name+".rs")).read_text() + "\n" + rust_adapter(task)
            (wd / "solution.rs").write_text(solution)
            obj = "solution.a"
            run("rustc", "--edition=2021", "-O", "-C", "target-cpu=native", "--crate-name=solution",
                "--crate-type=staticlib", "solution.rs", "-o", obj)
        elif variant == "blood":
            wd = root / "fixture"
            wd.mkdir()
            env.update(BLOOD_CACHE_DIR=str(root/"cache"), HOME=tmp, TMPDIR=tmp)
            sp.run(["git", "init", "-q"], cwd=wd, env=env, check=True)
            (wd / "lib.blood").write_text(template(name+".blood", task, params, True))
            shutil.copyfile(NATIVE / "package.blood", wd / "package.blood")
            run("blood", "build", "fixture", "--release", "--emit", "staticlib", "--emit-header",
                "out.h", "-o", "work.a")
            gen = calls[-1]
            solution = (NATIVE / (name+"_adapter.c")).read_text()
            libs.append("work.a")
            defs.append("-DBLOOD")
        elif variant.startswith("zig"):
            solution = template(name+".zig", task, params)
            (wd / "solution.zig").write_text(solution)
            run("zig", "build-obj", "solution.zig", "-O", "Release"+variant[3:], "-lc", "-fPIC",
                "-fstrip", "-fllvm", "-femit-bin="+obj, "--cache-dir", "cache")
        elif variant == "goose":
            (wd / "solution.goose").write_text(template(task+".goose", task, params))
            run("goose", "--offline", "--standalone", "--header", "go.h", "-o", "go.c", "solution.goose")
            gen = calls[-1]
            solution = '#include "go.c"\n' + (NATIVE / (task+".c")).read_text().replace('#include "go.h"', '')
            defs.append("-DGOOSE")
        else:
            solution = "".join(f"#define {key} {v}\n" for key, v in params)
            solution += (NATIVE / (name+".cpp" if cpp else variant+".c")).read_text() + "\n"
            solution += ('extern "C" ' if cpp else '') + adapter(task)

        if variant != "rust" and not variant.startswith("zig"):
            (wd / src).write_text(solution)
            run(cc, "-std=c++20" if cpp else "-std=c11", *flags, "-c", src, "-o", obj)
            if san:
                syms = sp.check_output(["nm", "-u", obj], cwd=wd)
                assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms
        (wd / "driver.c").write_bytes(driver)
        run("gcc", "-std=c11", *(SAN if san else FAST), *defs, "-c", "driver.c", "-o", "driver.o")
        run(cc, *([*SAN, "-no-pie"] if san else []), "driver.o", obj, *libs,
            "-lm", "-ldl", "-pthread", "-o", "exec")
        (wd / "exec").replace(dest)
        return dict(sha=digest(dest.read_bytes()), bytes=dest.stat().st_size,
                    build_ns=sum(calls), emit_ns=gen, unit_ns=calls[-3],
                    driver_ns=calls[-2], link_ns=calls[-1])
