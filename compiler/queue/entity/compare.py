"""Rebuild the previous candidates alongside both entity layouts."""
import csv
import difflib
import random
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

import tiktoken
from proto import lower

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import build
from experiment import inputs
from oracle import model


def measure(d):
    sources = {p.parent.name: p for p in sorted(Path("../solutions").glob("*/queue.*"))}
    sources["control"] = Path("../control/queue.nova")
    enc = tiktoken.get_encoding("o200k_base")
    cases = [(args, model(*args)) for args in inputs()]
    stress = (5000000, 1741, 7)
    impl = {}
    for trial in (1, 2):
        for layout in ("dense", "pool", "packed"):
            sources[f"{layout}{trial}"] = Path(f"trial{trial}/queue.nova")
    print("syntax tokens", len(enc.encode(Path("syntax.txt").read_text())))
    with open("validation.csv", "w") as out:
        stats = csv.writer(out, lineterminator="\n")
        stats.writerow("sample base final added deleted lowered cases failed stress".split())
        for label, src in sources.items():
            folder = d / label
            folder.mkdir()
            before = (Path("../base")/src.name).read_text()
            after = src.read_text()
            if label.startswith(("dense", "pool", "packed")):
                emitted = lower(after, label[:-1])
                src = folder/"lowered.nova"
                src.write_text(emitted)
            else:
                emitted = after
            fn = impl[label] = build(src, folder)
            failures = [args for args, expected in cases if fn(*args) != expected]
            diff = list(difflib.unified_diff(before.splitlines(True),
                                             after.splitlines(True), n=0))[2:]
            def count(s):
                return len(enc.encode(s))
            edits = [count("".join(l[1:] for l in diff if l.startswith(sign)))
                     for sign in "+-"]
            digest = fn(*stress)
            stats.writerow([label, count(before), count(after), *edits,
                            count(emitted), len(cases), len(failures), digest])
            if failures or digest != 339602863:
                raise ValueError((label, failures[:5], digest))
            print(label, "validated", flush=True)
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
                print(width, key, statistics.quantiles(series, n=4))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp))
