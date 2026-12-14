"""Run from compiler/pilot on 64-bit Linux. Requires tiktoken, rustc and cc."""
import csv
import ctypes
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

import tiktoken

import reference

TASKS = ["peak", "dedup", "tickets"]
LANGS = ["nova", "c", "rs"]
SIZE = 200000
ROUNDS = 21
REPS = 12


def build(d, task, lang):
    path = d / f"{task}_{lang}.so"
    source = Path(f"{task}.{lang}")
    symbol = task
    if lang == "rs":
        wrapper = d / f"export_{task}.rs"
        wrapper.write_text(source.read_text() + f"""
#[no_mangle]
pub extern "C" fn entry(n: usize, seed: usize) -> usize {{
    {task}(n, seed)
}}
""")
        symbol = "entry"
        sp.run(["rustc", "--edition=2021", "-O", "-C", "target-cpu=native",
                "--crate-type=cdylib", wrapper, "-o", path], check=True)
    else:
        if lang == "nova":
            symbol = "fn_" + task
            generated = d / (task + ".c")
            sp.run([sys.executable, "../nova01.py", "--library", "--opt-ranges",
                    "--emit-c", source, "-o", generated], check=True)
            source = generated
        sp.run(["cc", "-std=c11", "-O3", "-march=native", "-shared", "-fPIC",
                source, "-o", path], check=True)
    fn = getattr(ctypes.CDLL(str(path)), symbol)
    fn.restype = ctypes.c_size_t
    fn.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    return fn


def check(task, impl, cases):
    for n, seed in cases:
        expected = getattr(reference, task)(n, seed)
        for lang, fn in impl.items():
            value = fn(n, seed)
            if value != expected:
                raise ValueError((task, lang, n, seed, value, expected))


def run(d):
    rng = random.Random(177)
    cases = [(n, s) for n in (0, 1, 2, 3, 63, 64, 65, 256, 257, 258, 1024)
             for s in (0, 1, 63, 64, 199, 299, 300, 999999)]
    cases += [(rng.randrange(5000), rng.randrange(1000001)) for _ in range(128)]
    cases += [(SIZE, s) for s in (0, 299, 999999)]
    enc = tiktoken.get_encoding("o200k_base")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["task", "lang", "tokens", "cases", "round", "ns_total", "digest"])
    for task in TASKS:
        impl = {lang: build(d, task, lang) for lang in LANGS}
        counts = {lang: len(enc.encode(Path(f"{task}.{lang}").read_text()))
                  for lang in LANGS}
        check(task, impl, cases)
        times = {lang: [] for lang in LANGS}
        for r in range(ROUNDS):
            seeds = [rng.randrange(1000001) for _ in range(REPS)]
            ref = None
            for lang in rng.sample(LANGS, len(LANGS)):
                fn = impl[lang]
                start = perf_counter_ns()
                values = [fn(SIZE, seed) for seed in seeds]
                elapsed = perf_counter_ns() - start
                if ref is not None and values != ref:
                    raise ValueError((task, lang, r))
                ref = values
                times[lang].append(elapsed / REPS / 1e6)
                out.writerow([task, lang, counts[lang], len(cases), r, elapsed, sum(values)])
        for lang in LANGS:
            print(task, lang, counts[lang], statistics.median(times[lang]),
                  statistics.quantiles(times[lang], n=4), file=sys.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
