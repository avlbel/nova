"""Read the wide-record series by default. Native execution is opt-in."""
import argparse
from array import array
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler
from versus_c.calls import measure as base
from versus_c.goose.series import TAG, TIP, identify, sha, summarize

W = (2, 8, 64)
REPS = {2: 2048, 8: 512, 64: 64}
MODES = ("nova", "field", "c", "cpp", "rust", "tag", "tip", "manual")
ORDERS = ("random", "grouped")
N, SEED, ROUNDS = 131072, 191208, 48
SCALAR_FLAGS = ("-fno-vectorize", "-fno-slp-vectorize")
EDGE = [0, 999, 1000, base.MAX, 1, 1001, 998, base.MAX-1]


@dataclass(frozen=True)
class Series:
    modes: tuple
    seed: int
    rounds: int
    reps: dict
    pairs: tuple


WIDE = Series(MODES, SEED, ROUNDS, REPS,
              tuple((m, "nova") for m in MODES if m != "nova")+(("tag", "tip"), ("manual", "tip")))
BOUND = Series(("nova", "ir", "bound", "c", "cpp", "rust", "tip"), 191210, 32,
               {2: 256, 8: 128, 64: 16},
               (("nova", "ir"), ("ir", "bound"), ("c", "bound"), ("cpp", "bound"),
                ("rust", "bound"), ("tip", "bound")))


def checked_bound(text):
    """Audit the only difference from the IR baseline outside the build timer."""
    from ir01 import optimize
    from versus_c.bounds.proof import generate
    raw = optimize(text)[0].build(True)
    code, sites = generate(text)
    assert len(sites) == 1 and sites[0][0] == "report"
    check = f'check(t9<=SIZE_MAX-((size_t)UINT64_C(1)),"overflow","{sites[0][1]}");'
    assert raw.count(check) == 1 and raw.replace(check, "") == code
    return code


def keys(n):
    rng = Random(SEED)
    values = (EDGE+[rng.randrange(2048) for _ in range(max(n-len(EDGE), 0))])[:n]
    return values, sorted(values, key=lambda x: x >= 1000)


def packed(data, width):
    assert sys.byteorder == "little" and array("Q").itemsize == 8
    words = array("Q")
    words.frombytes(Random(SEED+width).randbytes(8*width*len(data)))
    words[::width] = array("Q", data)
    return words


def inputs(folder=None):
    for w in W:
        for label, data in zip(ORDERS, keys(N), strict=True):
            words = packed(data, w)
            if folder:
                with (folder/f"{w}_{label}").open("xb") as f:
                    words.tofile(f)
            yield dict(width=w, order=label, count=len(data), expected=sum(x >= 1000 for x in data),
                       sha256=sha256(words).hexdigest())


def driver(w):
    text = (base.P1/"driver.c").read_text()
    for old, new in [
        ("#include <time.h>", "#include <time.h>\n#include <string.h>"),
        ("size_t *data =", f"size_t (*data)[{w}] ="),
        ("size_t block[1024];", f"size_t block[1024][{w}];"),
        ("block[j] != data[i+j]", "memcmp(block[j], data[i+j], sizeof(*data)) != 0"),
    ]:
        assert text.count(old) == 1
        text = text.replace(old, new)
    return text


def source(w, mode):
    fields = ["key"]+[f"tail{i}" for i in range(1, w)]
    if mode in ("nova", "field", "ir", "bound", "scalar"):
        members = "\n".join(f"    {k}: usize" for k in fields)
        access = "let row = events[i]\n        if row.key" if mode != "field" else "if events[i].key"
        return f"""struct Record {{
{members}
}}
fn report(events: &Array<Record>) -> usize {{
    var total: usize = 0
    var i: usize = 0
    while i < events.len {{
        {access} >= 1000 {{ total = total + 1 }}
        i = i + 1
    }}
    return total
}}
"""
    if mode in ("tag", "tip", "manual"):
        members = ", ".join(f"{k}: u64" for k in fields)
        loop = """var total: i64 = 0;
    var i: i64 = 0;
    while i < events.len {
        if events[i].key >= 1000 { total += 1; }
        i += 1;
    }
    return total;"""
        work = loop if mode == "manual" else "return count(events) { it.key >= 1000 };"
        return f"""import std;
struct Record {{ {members} }}
export fn report(events: Record[:]) -> i64 {{
    {work}
}}
fn main() {{}}
"""
    if mode == "rust":
        members = ", ".join(f"{k}: u64" for k in fields)
        return f"""#[repr(C)]
pub struct Record {{ {members} }}
const _: () = assert!(std::mem::size_of::<Record>() == {w*8});
#[no_mangle]
pub unsafe extern "C" fn run(n: usize, data: *const Record) -> usize {{
    let events = std::slice::from_raw_parts(data, n);
    events.iter().filter(|row| row.key >= 1000).count()
}}
"""
    assert mode in ("c", "cpp")
    return f"""#include <stddef.h>
#include <stdint.h>
typedef struct {{ uint64_t {", ".join(fields)}; }} Record;
#ifdef __cplusplus
static_assert(sizeof(Record) == {8*w});
extern "C"
#else
_Static_assert(sizeof(Record) == {8*w}, "record layout");
#endif
size_t run(size_t n, void *data) {{
    const Record *events = (const Record *)data;
    size_t total = 0;
    for (size_t i = 0; i < n; ++i) total += events[i].key >= 1000;
    return total;
}}
"""


def compile_one(folder, w, mode, tools, sanitize):
    d = folder/f"{w}_{mode}"
    d.mkdir()
    flags = list(base.FLAGS)
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]

    def call(*args):
        sp.run(args, cwd=d, check=True, timeout=90)

    text = source(w, mode)
    (d/"driver.c").write_text(driver(w))
    compiler = "g++" if mode == "cpp" else "cc"
    goose = mode in ("tag", "tip", "manual")
    if mode in ("bound", "ir", "scalar"):
        from ir01 import optimize
        from versus_c.bounds.proof import generate
        checked_bound(text)
    start = perf_counter_ns()
    if goose:
        (d/"work.goose").write_text(text)
        tool = tools["tip" if mode == "manual" else mode]
        call(tool, "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        kernel = f"""#include <stddef.h>
#include "go.h"
_Static_assert(sizeof(Record_g) == {w*8}, "record layout");
size_t run(size_t n, void *data) {{
    return (size_t)report((sl_Record_g){{data, n}});
}}
"""
        (d/"kernel.c").write_text(kernel)
        call("cc", *flags, "-DGOOSE", "driver.c", "go.c", "kernel.c",
             "-lm", "-ldl", "-lpthread", "-o", "app")
    else:
        call("cc", *flags, "-std=c11", "-c", "driver.c", "-o", "driver.o")
        if mode == "rust":
            (d/"kernel.rs").write_text(text)
            call("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
                 "--crate-type=staticlib", "kernel.rs", "-o", "kernel.a")
            call("cc", *flags, "driver.o", "kernel.a", "-lm", "-ldl", "-lpthread", "-o", "app")
        else:
            if mode in ("nova", "field", "ir", "bound", "scalar"):
                (d/"work.nova").write_text(text)
                if mode in ("bound", "scalar"):
                    code = generate(text)[0]
                elif mode == "ir":
                    code = optimize(text)[0].build(True)
                else:
                    code = Compiler(text).build(library=True)
                kernel = code+f"""
_Static_assert(sizeof(S_Record) == {w*8}, "record layout");
size_t run(size_t n, void *data) {{
    Array_0_Record rows = {{.data=data, .len=n}};
    return fn_report(&rows);
}}
"""
            else:
                kernel = text
            (d/"kernel.c").write_text(kernel)
            lang = ["-x", "c++", "-std=c++20"] if mode == "cpp" else ["-std=c11"]
            kernel_flags = SCALAR_FLAGS if mode == "scalar" else ()
            call(compiler, *flags, *kernel_flags, *lang, "-c", "kernel.c", "-o", "kernel.o")
            call(compiler, *flags, "driver.o", "kernel.o", "-o", "app")
    elapsed = perf_counter_ns()-start
    exe = d/"app"
    item = dict(width=w, mode=mode, ns=elapsed, size=exe.stat().st_size,
                source_sha256=sha256(text.encode()).hexdigest(),
                generated=sha(d/("go.c" if goose else "kernel.c")) if mode != "rust" else "-")
    return exe, item


def build(folder, tools, sanitize=False, series=WIDE):
    jobs = [(w, m) for w in W for m in series.modes if not sanitize or m != "rust"]
    Random(series.seed+1).shuffle(jobs)
    apps, builds, symbols = {}, [], []
    for w, m in jobs:
        exe, item = compile_one(folder, w, m, tools, sanitize)
        builds.append(item)
        apps[w, m] = exe
        if not sanitize:
            part = list(base.symbols(exe, str(w), m, ("fn_report",)))
            assert any(row["symbol"] == "run" for row in part)
            symbols.extend(part)
    for w in W:
        for values in ([], [0], [999], [1000], [base.MAX], EDGE, [999]*127, [1000]*127, keys(513)[0]):
            data = packed(values, w)
            path = folder/"control"
            path.write_bytes(data.tobytes())
            answer = sum(x >= 1000 for x in values)
            for (width, m), app in apps.items():
                if width == w:
                    base.invoke(app, path, len(values), answer, 1)
    return apps, builds, symbols


def comparisons(series=WIDE):
    pairs = series.pairs
    return [(w, o, a, b) for w in W for o in ORDERS for a, b in pairs]


def plan(series=WIDE):
    rng = Random(series.seed)
    pairs = comparisons(series)
    flips = {}
    for pair in pairs:
        flags = [0, 1]*(series.rounds//2)
        rng.shuffle(flags)
        flips[pair] = flags
    for i in range(series.rounds):
        rng.shuffle(pairs)
        for j, pair in enumerate(pairs):
            yield i, j, pair, flips[pair][i]


def run(root, folder, tools, series=WIDE):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = base.environment(cpu)
    env.update(seed=series.seed, rounds=series.rounds, goose=identify(tools))
    if "scalar" in series.modes:
        env["scalar_kernel_only"] = SCALAR_FLAGS
    data = {(r["width"], r["order"]): r for r in inputs(folder)}
    apps, builds, symbols = build(folder, tools, series=series)
    rows = []
    for i, j, (w, order, a, b), flip in plan(series):
        if j == 0:
            print("round", i+1, file=sys.stderr, flush=True)
        for side in (flip, 1-flip):
            m = (a, b)[side]
            row = data[w, order]
            ns, peak = base.invoke(apps[w, m], folder/f"{w}_{order}", N, row["expected"], series.reps[w])
            rows.append(dict(round=i, position=j, width=w, order=order, a=a, b=b, mode=m,
                             reps=series.reps[w], ns=ns, peak_kib=peak))
    root.mkdir()
    for name, items in dict(builds=builds, inputs=list(data.values()), symbols=symbols, results=rows).items():
        base.write(root/(name+".csv"), items)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def directory(bound, clang):
    if clang and not bound:
        raise ValueError("the Clang replication requires --bound")
    return HERE/"clang" if clang else HERE/"bound" if bound else HERE


def verify_backend(clang):
    for tool in ("cc", "g++"):
        version = sp.check_output([tool, "--version"], text=True).splitlines()[0]
        if ("clang" in version.lower()) != clang:
            raise ValueError("check cc and g++ on PATH against the chosen series")


def report(root, series=WIDE):
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["rounds"]) == (series.seed, series.rounds)
    assert [env["goose"][m]["commit"] for m in ("tag", "tip")] == [TAG, TIP]
    builds = base.read(root/"builds.csv")
    assert sorted((int(r["width"]), r["mode"]) for r in builds) == sorted(
        (w, m) for w in W for m in series.modes)
    for row in builds:
        text = source(int(row["width"]), row["mode"])
        assert row["source_sha256"] == sha256(text.encode()).hexdigest()
    data = base.read(root/"results.csv")
    assert len(data) == 2*series.rounds*len(comparisons(series))
    rows = iter(data)
    scores = {p: [] for p in comparisons(series)}
    for i, j, pair, flip in plan(series):
        w, order, a, b = pair
        times = [0, 0]
        for side in (flip, 1-flip):
            r = next(rows)
            expected = (str(i), str(j), str(w), order, a, b, (a, b)[side], str(series.reps[w]))
            assert tuple(r[k] for k in ("round", "position", "width", "order", "a", "b", "mode", "reps")) == expected
            assert int(r["ns"]) > 0 and int(r["peak_kib"]) > 0
            times[side] = int(r["ns"])/series.reps[w]/1e6
        scores[pair].append((*times, flip))
    print("width order A B medians_ms paired_percent [Q1,Q3] wins AB BA first second")
    for pair, values in scores.items():
        print(*pair, summarize(values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--check-build", action="store_true")
    action.add_argument("--verify-inputs", action="store_true")
    parser.add_argument("--tag", type=Path)
    parser.add_argument("--tip", type=Path)
    parser.add_argument("--bound", action="store_true", help="use the independent P2.1 series")
    parser.add_argument("--clang", action="store_true", help="Clang replication of --bound via PATH")
    opts = parser.parse_args()
    root = directory(opts.bound, opts.clang)
    series = BOUND if opts.bound else WIDE
    if not __debug__:
        parser.error("keep assertions")
    if opts.verify_inputs:
        assert base.read(root/"inputs.csv") == [{k: str(v) for k,v in r.items()} for r in inputs()]
        print("inputs verified")
    elif opts.run or opts.sanitize or opts.check_build:
        verify_backend(opts.clang)
        if not opts.tag or not opts.tip:
            parser.error("supply both --tag and --tip")
        tools = dict(tag=opts.tag.resolve(), tip=opts.tip.resolve())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            if opts.run:
                run(opts.run, folder, tools, series)
                report(opts.run, series)
            else:
                if opts.sanitize:
                    os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
                print(identify(tools))
                print("validated", len(build(folder, tools, opts.sanitize, series)[0]), "kernels")
    else:
        if opts.bound:
            assert (root/"inputs.csv").read_bytes() == (HERE/"inputs.csv").read_bytes()
            if opts.clang:
                def fingerprints(path):
                    return sorted((r["width"], r["mode"], r["source_sha256"], r["generated"])
                                  for r in base.read(path/"builds.csv"))
                assert fingerprints(root) == fingerprints(HERE/"bound")
        env = json.loads((root/"env.json").read_text())
        for tool in ("cc", "g++"):
            assert ("clang" in env["versions"][tool].lower()) == opts.clang
        report(root, series)
