"""Replay P2.1 inventory without editing it. --verify also runs numerical checks."""
import argparse
from collections import Counter
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ir01 import optimize
from nova01 import Compiler, Error
from versus_c.bounds.survey import sources
from versus_c.calls.measure import read, write
from versus_c.sums.proof import generate, MAX


def inventory():
    for group, name, src in sources():
        record = dict(group=group, source=name, status="ok", functions=0, accepted=0, sites="")
        try:
            Compiler(src).build(True)
        except Error as exc:
            record["status"] = exc.code
            yield record
            continue
        base, graphs = optimize(src)
        code, sites = generate(src)
        if not sites:
            assert code == base.build(True), name
        else:
            for fn, bound in sites.items():
                assert base.done[fn].split("{\n", 1)[1] in code
                assert f"v_{bound.argument}->len <= UINT64_C({bound.limit})" in code
        sp.run(["cc", "-std=c11", "-x", "c", "-fsyntax-only", "-"],
               input=code, text=True, timeout=15, check=True)
        record.update(functions=len(graphs), accepted=len(sites),
                      sites=" ".join(f"{f}@{b.site}={b.upper}" for f, b in sites.items()))
        yield record


DRIVER = r"""
int main(void) {
    size_t items[32], n = 0;
    while (n < 32 && scanf("%zu", &items[n]) == 1) ++n;
    Array_0_usize arr = {.data=items, .len=n};
    printf("%zu\n", fn_fold(&arr));
}
"""


def numerical():
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    stats = Counter()
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d)/"app"
        for k in (2, 3, 5, 7, 11, 17):
            hi = MAX//k
            expr = "y + r" if k % 2 else "r + y"
            src = f"""fn fold(a: &Array<usize>) -> usize {{
var j: usize = 0
var r: usize = 0
while j < a.len {{
let t = a[j]
let y = t % {hi+1}
r = {expr}
j = j + 1
}}
return r
}}
"""
            guarded, sites = generate(src)
            assert sites["fold"].limit == k and sites["fold"].upper == hi
            cases = [[], [MAX], [hi]*(k-1), [hi]*k, [hi]*k+[1], [hi]*(k+1),
                     [hi+1]*(k+1), [1]*(k+2), [MAX-i for i in range(k+2)]]
            for code in (Compiler(src).build(True), optimize(src)[0].build(True), guarded):
                sp.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input=code+DRIVER, cwd=d, text=True, timeout=15, check=True)
                for data in cases:
                    x = sum(v % (hi+1) for v in data)
                    if x > MAX:
                        want = (-signal.SIGABRT, "", "7:5: Nova trap: overflow\n")
                        stats["overflow"] += 1
                    else:
                        want = (0, f"{x}\n", "")
                        stats["within" if len(data) <= k else "beyond"] += 1
                    p = sp.run([exe], cwd=d, input=" ".join(map(str, data)),
                               capture_output=True, text=True, timeout=10)
                    assert (p.returncode, p.stdout, p.stderr) == want, (k, data, p)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    path = args.out or HERE/"survey.csv"
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        records = list(inventory())
        print("processes", numerical())
        if args.out:
            write(path, records)
        assert read(path) == [{k: str(v) for k, v in r.items()} for r in records]
    rows = read(path)
    for group in ("file", "extra", "assembly"):
        part = [r for r in rows if r["group"] == group]
        print(group, len(part), Counter(r["status"] for r in part),
              *(sum(int(r[key]) for r in part) for key in ("functions", "accepted")))
