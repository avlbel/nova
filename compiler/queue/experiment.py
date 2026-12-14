"""Run from compiler/queue on Linux x86-64, CPython 3.12."""
import csv
import difflib
import random
import statistics
import subprocess as sp
import tempfile
from pathlib import Path
from time import perf_counter_ns

import tiktoken

from build import build
from oracle import model


def inputs():
    rng = random.Random(2315)
    # Check every prefix, including the empty queue.
    for width in [1, 2, 3, 8, 31]:
        for seed in [0, 7, 191, 2147483646]:
            for n in range(65):
                yield n, seed, width
    for _ in range(400):
        yield rng.randrange(1, 5000), rng.randrange(2147483647), rng.choice(
            [1, 2, 4, 17, 100, 255, 1024, 4096])


def measure(d):
    srcs = {p.parent.name: p for p in sorted(Path("solutions").glob("*/*"))}
    srcs["control"] = Path("control/queue.nova")
    enc = tiktoken.get_encoding("o200k_base")
    cases = [(args, model(*args)) for args in inputs()]
    baseline = [(args, model(*args, legacy=True)) for args, _ in cases[:1300:13]]
    for src in Path("base").glob("queue.*"):
        folder = d / src.suffix[1:]
        folder.mkdir()
        original = build(src, folder)
        if any(original(*args) != expected for args, expected in baseline):
            raise ValueError(src)
    impl = {}
    sp.run(["cc", "-O2", "memory.c", "-ldl", "-o", d/"memory"], check=True)
    with open("validation.csv", "w") as out, open("memory.csv", "w") as mem:
        stats = csv.writer(out, lineterminator="\n")
        stats.writerow("sample read final added deleted tested failed".split())
        mem.write("sample,calls,rss_kib,malloc_bytes\n")
        for label, src in srcs.items():
            folder = d / label
            folder.mkdir()
            fn = impl[label] = build(src, folder)
            failures = [args for args, expected in cases if fn(*args) != expected]
            before, after = (Path("base")/src.name).read_text(), src.read_text()
            diff = list(difflib.unified_diff(before.splitlines(True),
                                             after.splitlines(True), n=0))[2:]
            def count(s):
                return len(enc.encode(s))
            edits = [count("".join(l[1:] for l in diff if l.startswith(sign)))
                     for sign in "+-"]
            stats.writerow([label, count(before), count(after), *edits, len(cases), len(failures)])
            if failures:
                raise ValueError((label, failures[:5]))
            lines = sp.check_output([d/"memory", folder/"q.so", fn.__name__], text=True)
            for line in lines.splitlines():
                mem.write(label + "," + line + "\n")
            print(label, "validated", flush=True)
    # One tiny set of live keys, many more removals than capacity.
    stress = (5000000, 1741, 7)
    values = {fn(*stress) for fn in impl.values()}
    for label, src in srcs.items():
        if src.suffix == ".nova":
            folder = d / ("small_" + label)
            folder.mkdir()
            values.add(build(src, folder, cap=8)(*stress))
    if len(values) != 1:
        raise ValueError(values)
    print("stress", values)
    rng = random.Random(492)
    with open("timing.csv", "w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow("sample width round ns hash".split())
        for width in (32, 4096):
            times = {key: [] for key in impl}
            for r in range(15):
                results = set()
                for key in rng.sample(list(impl), len(impl)):
                    t = perf_counter_ns()
                    val = impl[key](500000, 617+r, width)
                    elapsed = perf_counter_ns() - t
                    results.add(val)
                    times[key].append(elapsed/1e6)
                    writer.writerow([key, width, r, elapsed, val])
                if len(results) != 1:
                    raise ValueError(results)
            for key, series in times.items():
                print(width, key, statistics.median(series))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp))
