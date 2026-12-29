"""External Wallet controls. One call per wallet, using loop_bench's expanded driver."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

BASE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BASE / d) for d in ("forms", "loops")]
from wallet_lab import CC, N, RETRY, expanded
from native_loop import TASKS, vector, wrapper
from cards import config, digest
from forge import CHECK_ENV, FAST, NATIVE, OTHERS, SAN, rust_adapter, template

BLOCKS = (0, 5)
INSTRUMENTED = ("cpp", "goose")
PARTS = ("probe", "short", "wide")


def once(src, old, new):
    assert src.count(old) == 1, old
    return src.replace(old, new)


def source(task, block, name):
    """Reuse the batch templates. Change only input decoding and event generation."""
    assert task in TASKS and name in OTHERS and block in BLOCKS
    params = list(zip(("TTL", "DAILY"), config("W", block)))
    if name == "cpp":
        src = "".join(f"#define {key} {v}\n" for key, v in params)
        src += (NATIVE / "wallet.cpp").read_text() + '\nextern "C" ' + wrapper(task, False)
        return src
    if name == "rust":
        src = "".join(f"const {key}: usize = {v};\n" for key, v in params)
        src += (NATIVE / "wallet.rs").read_text() + "\n" + rust_adapter("W")
        if task == "generate":
            src = once(src, """    let mut s = start(initial);
    for i in 0..count {
        event(&mut s,*ops.add(2*i),*ops.add(2*i+1));""",
                       """    let mut r = if count == 0 { initial } else { *ops };
    let mut s = start(r % 1001);
    for _ in 0..count {
        r = (r * 48271 + 1) % 2147483647;
        event(&mut s, r % 12, (r / 12) % 501);""")
        return src
    if name.startswith("zig"):
        src = template("wallet.zig", "W", params)
        if task == "generate":
            src = once(src, """    var wallet = Wallet{ .balance = initial, .high = initial, .low = initial };
    for (0..count) |i| wallet.event(ops.?[2 * i], ops.?[2 * i + 1]);""",
                       """    var r = if (count == 0) initial else ops.?[0];
    const balance = r % 1001;
    var wallet = Wallet{ .balance = balance, .high = balance, .low = balance };
    for (0..count) |_| {
        r = (r * 48271 + 1) % 2147483647;
        wallet.event(r % 12, (r / 12) % 501);
    }""")
        return src
    if name == "blood":
        src = template("wallet.blood", "W", params, blood=True)
        if task == "generate":
            src = once(src, "    let s = Wallet { balance: initial, high: initial, low: initial }",
                       """    let r = if ops.len() == 0 { initial } else { ops[0] }
    let balance = r % 1001
    let s = Wallet { balance: balance, high: balance, low: balance }""")
            src = once(src, "        event(mut s, ops[i], ops[i + 1])",
                       """        r = (r * 48271 + 1) % 2147483647
        event(mut s, r % 12, (r / 12) % 501)""")
        return src
    assert name == "goose"
    src = template("W.goose", "W", params)
    if task == "generate":
        src = once(src, "    var s = Wallet { balance: initial, ceiling: 10000, daily: DAILY, high: initial, low: initial, .. };",
                   """    var r = initial;
    if ops.len != 0 { r = ops[0]; }
    let balance = r % 1001;
    var s = Wallet { balance: balance, ceiling: 10000, daily: DAILY, high: balance, low: balance, .. };""")
        src = once(src, "        let code = dispatch(s, ops[i], ops[i + 1]);",
                   """        r = (r * 48271 + 1) % 2147483647;
        let code = dispatch(s, r % 12, (r / 12) % 501);""")
    return src


def without_clock():
    driver = expanded()
    driver = driver[:driver.index("static uint64_t now")] + driver[driver.index("int main("):]
    driver = once(driver, "uint64_t begin = now();", "")
    driver = once(driver, "uint64_t elapsed = now() - begin;", "uint64_t elapsed = 1;")
    assert "now(" not in driver
    return driver


def build(dest: Path, task: str, cc: str, block: int, name: str, san=False):
    return _compile(dest, cc, name, source(task, block, name), san, checking=False)


def _compile(dest, cc, name, src, san, checking):
    assert __debug__ and dest.is_absolute() and not dest.exists()
    assert cc in CC and (not san or name in INSTRUMENTED)
    flags = list(SAN if san else FAST)
    if san and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    cpp = name == "cpp"
    compiler = {"gcc": "g++", "clang": "clang++"}[cc] if cpp else cc
    with TemporaryDirectory(dir=dest.parent) as tmp:
        wd = Path(tmp)
        env = dict(os.environ, TMPDIR=tmp, ZIG_GLOBAL_CACHE_DIR=str(wd / "zig-global"))
        calls = []

        def run(*cmd):
            if not checking:
                start = monotonic_ns()
            p = sp.run(cmd, cwd=wd, env=env, capture_output=True, timeout=90)
            if not checking:
                calls.append(monotonic_ns() - start)
            if p.returncode:
                raise RuntimeError(cmd, p.returncode, p.stdout[-1000:], p.stderr[-3000:])

        defs = ["-DWALLET"]
        obj = "solution.o"
        libs = []
        if name == "rust":
            (wd / "solution.rs").write_text(src)
            obj = "solution.a"
            run("rustc", "--edition=2021", "-O", "-C", "target-cpu=native", "--crate-name=solution",
                "--crate-type=staticlib", "solution.rs", "-o", obj)
        elif name.startswith("zig"):
            (wd / "solution.zig").write_text(src)
            run("zig", "build-obj", "solution.zig", "-O", "Release"+name[3:], "-lc", "-fPIC",
                "-fstrip", "-fllvm", "-femit-bin="+obj, "--cache-dir", "cache")
        else:
            if name == "blood":
                env.update(HOME=tmp, BLOOD_CACHE_DIR=str(wd / "cache"))
                wd = wd / "fixture"
                wd.mkdir()
                sp.run(["git", "init", "-q"], cwd=wd, env=env, check=True)
                (wd / "lib.blood").write_text(src)
                (wd / "package.blood").write_bytes((NATIVE / "package.blood").read_bytes())
                run("blood", "build", "fixture", "--release", "--emit", "staticlib", "--emit-header",
                    "out.h", "-o", "work.a")
                src = (NATIVE / "wallet_adapter.c").read_text()
                assert "run_trial(initial, ops, 2 * count, out, 23);\n    if (blood_last_trap_code() != 0) abort();" in src
                defs.append("-DBLOOD")
                libs.append("work.a")
            elif name == "goose":
                (wd / "solution.goose").write_text(src)
                run("goose", "--offline", "--standalone", "--header", "go.h", "-o", "go.c", "solution.goose")
                src = '#include "go.c"\n' + once((NATIVE / "W.c").read_text(), '#include "go.h"', '')
                defs.append("-DGOOSE")
            else:
                assert cpp
            path = "solution.cpp" if cpp else "solution.c"
            (wd / path).write_text(src)
            run(compiler, "-std=c++20" if cpp else "-std=c11", *flags, "-c", path, "-o", obj)
        (wd / "driver.c").write_text(without_clock() if checking else expanded())
        run(cc, "-std=c11", *flags, *defs, "-c", "driver.c", "-o", "driver.o")
        if san:
            for unit in (obj, "driver.o"):
                symbols = sp.check_output(["nm", "-u", unit], cwd=wd)
                assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols, unit
        run(compiler, *([*flags, "-no-pie"] if san else []), "driver.o", obj, *libs,
            "-lm", "-ldl", "-pthread", "-o", "exec")
        (wd / "exec").replace(dest)
        return dict(sha=digest(dest.read_bytes()), bytes=dest.stat().st_size, build_ns=sum(calls))


def check(vectors):
    known = {}
    for line in (RETRY / "loops/checked.jsonl").read_text().splitlines():
        block, task, _, _, _, _, _, replies = json.loads(line)
        assert known.setdefault((block, task), replies) == replies
    for block in BLOCKS:
        for task in TASKS:
            examples = [vector(task, vectors, part, block) for part in PARTS]
            replies = [digest(reply) for _, reply in examples]
            assert replies == known[block, task]
            for data, reply in examples:
                assert len(reply) == 23 * 8 * int.from_bytes(data[:8], "little")
            for name in OTHERS:
                src = source(task, block, name)
                for cc in CC:
                    for san in ((False, True) if name in INSTRUMENTED else (False,)):
                        key = [block, task, name, cc, san]
                        with TemporaryDirectory() as tmp:
                            exe = Path(tmp).resolve() / "run"
                            _compile(exe, cc, name, src, san, checking=True)
                            for part, (data, reply) in zip(PARTS, examples):
                                p = sp.run([exe], cwd=tmp, env=CHECK_ENV, input=data,
                                           capture_output=True, timeout=30)
                                assert not p.returncode and not p.stderr, (key, part, p.returncode, p.stderr[:500])
                                assert p.stdout == (1).to_bytes(8, "little") + reply*N, (key, part)
                        print(json.dumps([*key, digest(src.encode()), replies]), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("vectors", type=Path)
    if not __debug__:
        parser.error("keep assertions")
    check(parser.parse_args().vectors)
