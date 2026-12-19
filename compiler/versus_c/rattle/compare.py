"""Opt-in Rattle build for the P3 calls experiment. No proof covers this C image."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.calls import measure as calls

MODE = "rattle_ffi"
REV = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
ROOT = """#[global_allocator]
static HEAP: std::alloc::Heap = std::alloc::Heap;

mod kernel;
"""


def prepare(root):
    root.mkdir()
    for task in calls.TASKS:
        d = root/task
        (d/"src").mkdir(parents=True)
        shutil.copyfile(calls.P1/"driver.c", d/"driver.c")
        shutil.copyfile(HERE/"package.bazel", d/"BUILD.bazel")
        code = calls.source(task, "rs")
        raw = "std::slice::from_raw_parts(data, n)"
        assert code.count(raw) == code.count("#[no_mangle]") == 1
        code = code.replace(raw, "unsafe { "+raw+" }")
        (d/"src/kernel.rs").write_text(code.replace("#[no_mangle]", "#[unsafe(no_mangle)]"))
        (d/"src/lib.rs").write_text(ROOT)


def prerequisites(module):
    compiler = module/"build/rattle"
    if not compiler.is_file() or not os.access(compiler, os.X_OK):
        raise FileNotFoundError("missing executable build/rattle in Rattle module")
    if sp.check_output(["git", "rev-parse", "HEAD"], cwd=module, text=True).strip() != REV:
        raise ValueError("unexpected Rattle revision, review the adapter before updating REV")
    if sp.check_output(["git", "status", "--porcelain"], cwd=module):
        raise ValueError("use a clean Rattle checkout")
    return dict(revision=REV, compiler_sha256=sha256(compiler.read_bytes()).hexdigest(),
                bazel=sp.check_output(["bazel", "--version"], cwd=module, text=True).strip(),
                proof=False, o3=True, whole_program=True)


def validate(folder, apps):
    calls.validate(folder, apps)
    fixtures = list(calls.inputs(folder))
    assert calls.read(calls.HERE/"inputs.csv") == [
        {k: str(v) for k, v in row.items()} for row in fixtures]
    for row in fixtures:
        for (task, _), exe in apps.items():
            calls.invoke(exe, folder/row["order"], row["count"], row[task], 1)


def check_source(folder):
    """Compile the shared kernels alone with rustc. Never register them as Rattle."""
    root = folder/"packages"
    prepare(root)
    apps = {}
    calls.driver(folder, False)
    for task in calls.TASKS:
        d = root/task
        sp.run(["rustc", "--edition=2024", "-Copt-level=3", "-Ctarget-cpu=native",
                "--crate-type=staticlib", "src/kernel.rs", "-o", "kernel.a"], cwd=d, check=True)
        sp.run(["cc", folder/"driver.o", "kernel.a", "-lm", "-ldl", "-lpthread", "-o", "app"],
               cwd=d, check=True)
        apps[task, "rustc_only"] = d/"app"
    validate(folder, apps)


def build(module, folder):
    meta = prerequisites(module)
    apps = {}
    with tempfile.TemporaryDirectory(dir=module, prefix="nova_p3_") as tmp:
        root = Path(tmp)/"kernels"
        prepare(root)
        package = root.relative_to(module)
        targets = [f"//{package}/{task}:app" for task in calls.TASKS]
        start = perf_counter_ns()
        sp.run(["bazel", "build", *targets], cwd=module, check=True)
        meta["bazel_batch_ns"] = perf_counter_ns()-start
        meta["executables"] = {}
        for task in calls.TASKS:
            exe = folder/(task+"_"+MODE)
            shutil.copy(module/"bazel-bin"/package/task/"app", exe)
            apps[task, MODE] = exe
            meta["executables"][task] = dict(size=exe.stat().st_size,
                                              sha256=sha256(exe.read_bytes()).hexdigest())
    validate(folder, apps)
    return apps, meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--check-source", action="store_true", help="rustc only, no timing")
    source.add_argument("--prepare", type=Path, help="new directory for inspection only")
    source.add_argument("--module", type=Path, help="trusted Rattle module containing build/rattle")
    source.add_argument("--read", type=Path, help="new joint series")
    parser.add_argument("--run", type=Path, help="with --module, write a NEW joint timing series")
    args = parser.parse_args()
    if not __debug__ or (args.run and not args.module):
        parser.error("use assertions and specify --module for --run")
    if args.check_source:
        with tempfile.TemporaryDirectory() as tmp:
            check_source(Path(tmp))
            print("rustc only: shared kernels validated")
    elif args.prepare:
        prepare(args.prepare)
    elif args.read:
        calls.report(args.read, calls.MODES+(MODE,))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            apps, meta = build(args.module.resolve(), d)
            print("Rattle FFI validated", meta)
            if args.run:
                calls.bench(args.run, d, apps, meta)
                calls.report(args.run, calls.MODES+(MODE,))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError) as exc:
        sys.exit(f"Rattle unavailable: {exc}")
