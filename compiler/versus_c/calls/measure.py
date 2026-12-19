"""Read the saved timing series. --run writes a NEW directory, never historical results."""
import argparse
from array import array
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
import re
import statistics as stats
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler

P1 = HERE.parent/"count"
MAX = 2**64 - 1
TASKS = {"repeat": "v + v", "same": "v + fee(x)", "different": "v + fee(x / 2)"}
MODES = ("nova", "c", "checked", "cpp", "rust", "goose", "nova_clang", "c_clang")
ROUNDS = 25
SEED = 7904
FLAGS = ["-O3", "-march=native"]


def source(task, ext):
    code = (HERE/("work."+ext)).read_text()
    assert code.count("v + v") == 1
    return code.replace("v + v", TASKS[task])


def nova(task):
    code = Compiler(source(task, "nova")).build(library=True)
    body = code.split("size_t fn_summary(", 2)[-1]
    assert body.count("fn_fee(") == (1 if task == "repeat" else 2)
    return code


def sample(n=1_000_000):
    state = 7903
    data = [0, MAX]
    for _ in range(n-2):
        state = (state*6364136223846793005 + 1442695040888963407) & MAX
        data.append(state)
    yield "random", data
    yield "grouped", sorted(data, key=lambda x: x % 113 == 17)
    yield "short", data[:4096]
    yield "hits", [x - x%113 + 17 if x - x%113 + 17 <= MAX else 17 for x in data]


def expected(data):
    def f(x):
        return 1 + x%31 + 8*(x%113 == 17)
    primary = sum(map(f, data))
    return primary*2, primary + sum(f(x >> 1) for x in data)


def inputs(folder=None):
    assert array("Q").itemsize == 8 and sys.byteorder == "little"
    for order, data in sample():
        same, different = expected(data)
        raw = array("Q", data).tobytes()
        if folder:
            (folder/order).write_bytes(raw)
        yield dict(order=order, count=len(data), hits=sum(x%113 == 17 for x in data),
                   repeat=same, same=same, different=different, sha256=sha256(raw).hexdigest())


def compile_kernel(folder, task, mode, sanitize=False):
    d = folder/f"{task}_{mode}"
    d.mkdir()
    flags = list(FLAGS)
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]

    def call(*args):
        sp.run(args, cwd=d, check=True, timeout=90)

    # The previously compiled common driver is outside the kernel build timer.
    start = perf_counter_ns()
    if mode == "rust":
        (d/"work.rs").write_text(source(task, "rs"))
        call("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
             "--crate-type=staticlib", "work.rs", "-o", "kernel.a")
        call("cc", "../driver.o", "kernel.a", "-lm", "-ldl", "-lpthread", "-o", "app")
    elif mode == "goose":
        (d/"work.goose").write_text(source(task, "goose"))
        call("goose", "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        # This version of the driver needs the generated header for goose_init / goose_exit.
        call("cc", *flags, "-I.", "-DGOOSE", P1/"driver.c", P1/"bridge.c", "go.c",
             "-lm", "-ldl", "-lpthread", "-o", "app")
    else:
        cc = "clang" if mode.endswith("_clang") else "g++" if mode == "cpp" else "cc"
        lang = ["-x", "c++", "-std=c++17"] if mode == "cpp" else ["-std=c11"]
        if mode.startswith("nova"):
            (d/"generated.h").write_text(nova(task))
            flags.append("-DNOVA")
        if mode == "checked":
            flags.append("-DCHECKED")
        (d/"kernel.c").write_text(source(task, "c"))
        call(cc, *lang, *flags, "-c", "kernel.c", "-o", "kernel.o")
        call(cc, *flags, "../driver.o", "kernel.o", "-o", "app")
    elapsed = perf_counter_ns()-start
    return d/"app", elapsed


def symbols(exe, task, mode, extra=()):
    """Fingerprint actual bytes of callable functions, including relative displacements."""
    info = sp.check_output(["nm", "-S", "--defined-only", exe], text=True)
    for line in info.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[-1] not in ("run", "fn_fee", "fn_summary", "report", "report_g", *extra):
            continue
        _, size, _, name = parts
        asm = sp.check_output(["objdump", "-d", "-Mintel", "--insn-width=16",
                               "--disassemble="+name, exe], text=True)
        raw = bytearray()
        instructions = 0
        for line in asm.splitlines():
            match = re.match(r"\s*[0-9a-f]+:\s+((?:[0-9a-f]{2} )+)", line)
            if match:
                raw.extend(bytes.fromhex(match[1]))
                instructions += 1
        assert len(raw) == int(size, 16), (task, mode, name, len(raw), size)
        yield dict(task=task, mode=mode, symbol=name, size=len(raw),
                   instructions=instructions, sha256=sha256(raw).hexdigest())


def invoke(exe, path, n, answer, reps):
    output = sp.check_output([exe, path, str(n), str(answer), str(reps)], cwd=exe.parent,
                             text=True, timeout=30)
    elapsed, peak = map(int, output.split())
    assert elapsed > 0 and peak > 0
    return elapsed, peak


def driver(folder, sanitize):
    flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"] if sanitize else []
    sp.run(["cc", *FLAGS, *flags, "-c", P1/"driver.c", "-o", folder/"driver.o"], check=True)


def validate(folder, executables):
    edge = [0, MAX, MAX-1, 1, 16, 17, 18, 30, 31, 32, 112, 113, 114, 129, 130, 131]
    for data in ([], [0], [MAX], edge, list(range(2048)), list(range(MAX-2047, MAX+1))):
        path = folder/"control"
        path.write_bytes(array("Q", data).tobytes())
        repeated, different = expected(data)
        for (task, mode), exe in executables.items():
            invoke(exe, path, len(data), different if task == "different" else repeated, 1)


def build(folder, sanitize=False):
    driver(folder, sanitize)
    builds, code, executables = [], [], {}
    modes = ("nova", "c", "checked") if sanitize else MODES
    order = [(task, mode) for task in TASKS for mode in modes]
    Random(SEED+1).shuffle(order)
    for task, mode in order:
        exe, ns = compile_kernel(folder, task, mode, sanitize)
        builds.append(dict(task=task, mode=mode, ns=ns, exe_bytes=exe.stat().st_size))
        code.extend(symbols(exe, task, mode))
        executables[task, mode] = exe
    validate(folder, executables)
    return builds, code, executables


def write(path, rows):
    with path.open("x", newline="") as out:
        writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def environment(cpu):
    versions = {name: sp.check_output([name, "--version"], text=True).splitlines()[0]
                for name in ("cc", "g++", "clang", "rustc", "goose")}
    result = dict(cpu=cpu, os=platform.platform(), python=platform.python_version(), versions=versions,
                  flags=FLAGS, seed=SEED, rounds=ROUNDS)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            result.setdefault(key.strip().replace("flags", "features"), value.strip())
    return result


def bench(root, folder, extra_apps=None, extra_meta=None):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = environment(cpu)
    fixture = list(inputs(folder))
    builds, code, executables = build(folder)
    modes = MODES
    if extra_apps:
        names = tuple(sorted({m for t, m in extra_apps}))
        assert not set(names).intersection(MODES)
        assert set(extra_apps) == {(t, m) for t in TASKS for m in names}
        executables.update(extra_apps)
        modes += names
        env["external"] = extra_meta
    order = [(r, t, m) for r in fixture for t in TASKS for m in modes]
    rng = Random(SEED)
    rows = []
    for i in range(ROUNDS):
        rng.shuffle(order)
        for j, (r, task, mode) in enumerate(order):
            reps = 200 if r["order"] == "short" else 5
            elapsed, peak = invoke(executables[task, mode], folder/r["order"], r["count"], r[task], reps)
            rows.append(dict(round=i, position=j, order=r["order"], task=task, mode=mode, reps=reps,
                             ns=elapsed, peak_kib=peak))
        print(f"round {i+1}/{ROUNDS}", flush=True, file=sys.stderr)
    root.mkdir()
    for name, items in (("inputs", fixture), ("builds", builds), ("symbols", code), ("results", rows)):
        write(root/(name+".csv"), items)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def paired(base, test):
    changes = [100*(y/x-1) for x,y in zip(base, test, strict=True)]
    q, _, t = stats.quantiles(changes, n=4, method="inclusive")
    return f"{stats.median(changes):+.2f} [{q:+.2f}, {t:+.2f}] {sum(x < 0 for x in changes)}/{len(changes)}"


def report(root, modes=MODES):
    data = read(root/"results.csv")
    fixture = read(root/"inputs.csv")
    assert len(data) == ROUNDS*len(TASKS)*len(modes)*len(fixture)
    order = [(r, t, m) for r in fixture for t in TASKS for m in modes]
    rng = Random(SEED)
    values = {}
    for i in range(ROUNDS):
        rng.shuffle(order)
        for j, (r, task, mode) in enumerate(order):
            row = data[i*len(order)+j]
            key = r["order"], task, mode
            assert key == (row["order"], row["task"], row["mode"])
            assert int(row["round"]) == i and int(row["position"]) == j
            reps = 200 if r["order"] == "short" else 5
            assert int(row["reps"]) == reps and int(row["ns"]) > 0
            values.setdefault(key, []).append(int(row["ns"])/reps/1e6)
    print("median ms", *modes)
    for item in fixture:
        label = item["order"]
        for task in TASKS:
            print(label, task, *(f"{stats.median(values[label,task,m]):.6f}" for m in modes))
        for mode in ("nova", "nova_clang", "c", "c_clang"):
            print(label, mode, "same vs repeat", paired(values[label,"repeat",mode], values[label,"same",mode]))
    for task in TASKS:
        for mode in modes:
            print(task, mode, "vs C", paired(values["random",task,"c"], values["random",task,mode]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--verify-inputs", action="store_true")
    action.add_argument("--check-build", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    if opts.verify_inputs:
        assert read(HERE/"inputs.csv") == [{k: str(v) for k, v in r.items()} for r in inputs()]
        print("inputs verified")
    elif opts.check_build or opts.sanitize:
        with tempfile.TemporaryDirectory() as d:
            if opts.sanitize:
                os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
            builds, code, _ = build(Path(d), opts.sanitize)
            print("verified", len(builds), "executables and", len(code), "symbols")
    else:
        if opts.run:
            with tempfile.TemporaryDirectory() as d:
                bench(opts.run, Path(d))
        report(opts.run or HERE)
