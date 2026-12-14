"""Fixed workload only. Never expose the diagnostic variants as compiler flags."""
import csv
import hashlib
import random
import re
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import FLAGS, HERE, TASKS

SHA = "4c6ad2bdb1ce8b84e159a51250042799f381dda6cbd62b67bb7252896c6d240d"


def strip_checks(src, kinds):
    result = []
    for line in src.splitlines(keepends=True):
        if line.lstrip().startswith("check("):
            if "B" in kinds and '"index out of range"' in line:
                continue
            if "C" in kinds and '"overflow"' in line:
                continue
            if "S" in kinds and ('"stack capacity"' in line or '"covered stack frame"' in line):
                continue
            if "D" in kinds and not any(x in line for x in
                    ('"stack size"', '"stack reservation failed"', '"no data stack"')):
                continue
        result.append(line)
    return "".join(result)


def guarded(src):
    # Proof and bounds in CHECKS.md apply only to this exact translation unit.
    prefix, functions = src.split("size_t fn_scan(", 1)
    functions = "size_t fn_scan(" + functions
    slow = functions.replace("size_t fn_", "static size_t slow_")
    fast = strip_checks(functions, "C")
    fast = re.sub(r'index_of\((t\d+),v_\w+.len,"[0-9:]+"\)', r'\1', fast)
    if "index_of(" in fast:
        raise ValueError("unrecognized index")
    # Keep pool slot checks, stack updates, cleanup and allocation checks.
    fast = re.sub(r'resize_frame\((v_\w+).frame,([^,]+),"[0-9:]+"\);',
                  r'\1.frame.stack->top = \1.frame.mark + \2;', fast)
    for task in TASKS:
        limit = 300000 if task == "pool" else 800000
        head = f"size_t fn_{task}(size_t v_n, size_t v_seed) {{"
        if fast.count(head) != 1:
            raise ValueError(head)
        fast = fast.replace(head, head + f"""
if (v_n > {limit} || v_seed > 1000000)
    return slow_{task}(v_n, v_seed);""")
    return prefix + """
_Static_assert(sizeof(size_t)==8 && NOVA_LIMIT(size_t)>=800000 &&
               NOVA_LIMIT(NLink)>=300000, "fast path requires sufficient capacity");
""" + slow + fast


def build(d):
    src = sp.check_output([sys.executable, "../nova01.py", "--library", "--emit-c",
                           "work.nova"], cwd=HERE, text=True)
    if hashlib.sha256(src.encode()).hexdigest() != SHA:
        raise ValueError("generated C changed, review proofs before running")
    builds = {"F": ["-DREUSE", "work.c"], "malloc": ["work.c"]}
    for name in ("A", "B", "C", "S", "BC", "D", "E"):
        path = d / (name + ".c")
        path.write_text(guarded(src) if name == "E" else strip_checks(src, name))
        builds[name] = [path]
    for name, sources in builds.items():
        sp.run(FLAGS + ["driver.c", *sources, "-o", d / name], cwd=HERE, check=True)
    return builds


def measure(d):
    builds = build(d)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("task round build first digest cold_ns warm20_ns hwm_kib peak_kib rss_kib".split())
    rng = random.Random(351)
    for r in range(21):
        for k in rng.sample(range(len(TASKS)), len(TASKS)):
            ref = None
            for name in rng.sample(list(builds), len(builds)):
                row = sp.check_output([d / name, str(k), str(r + 7)], text=True).split()
                if len(row) != 7 or (ref is not None and row[:2] != ref):
                    raise RuntimeError((TASKS[k], r, name, ref, row))
                ref = row[:2]
                out.writerow([TASKS[k], r, name, *row])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        measure(Path(tmp))
