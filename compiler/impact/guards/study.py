"""Check static call guards against the original and a counted copy of emitted C."""
import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.guards.cases import TASKS, EXTRA, sources, reference
from impact.guards.extract import extract
from nova01 import Compiler

DOMAIN = range(2048)
INPUTS = [*DOMAIN, *range(2**64 - 2048, 2**64)]
CASES = [*TASKS, *EXTRA]


def execute(text, entry, target, instrument, *, capture=False):
    code = Compiler(text).build(library=True)
    if capture and not instrument:
        raise ValueError("argument capture requires instrumentation")
    if instrument:
        header = f"size_t fn_{target}(size_t v_x) {{"
        assert code.count(header) == 1
        hook = " ++guard_hits;"
        if capture:
            hook += " guard_argument = v_x;"
            code = "#define GUARD_CAPTURE 1\n#include <stddef.h>\nstatic size_t guard_argument;\n" + code
        code = code.replace(header, header + hook)
    driver = r"""
#include <stdio.h>
int main(void) {
    size_t x;
    while (scanf("%zu", &x) == 1) {
        size_t v = fn_TARGET(x);
        guard_hits = 0;
#ifdef GUARD_CAPTURE
        guard_argument = 0;
#endif
        size_t result = fn_ENTRY(x);
#ifdef GUARD_CAPTURE
        printf("%zu %zu %u %zu\n", v, result, guard_hits, guard_argument);
#else
        printf("%zu %zu %u\n", v, result, guard_hits);
#endif
    }
    return 0;
}
""".replace("TARGET", target).replace("ENTRY", entry)
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"test"
        subprocess.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input="static unsigned guard_hits;\n"+code+driver, cwd=tmp,
                       text=True, timeout=15, check=True)
        result = subprocess.run([exe], input="".join(f"{x}\n" for x in INPUTS),
                                capture_output=True, cwd=tmp, text=True, timeout=10, check=True)
    return dict(zip(INPUTS, (tuple(map(int, s.split())) for s in result.stdout.splitlines()), strict=True))


def select(changed, plan=None):
    """Choose without observing consumer results or instrumented counts."""
    first = sorted(changed)
    if plan is not None:
        first.sort(key=lambda x: not plan.reaches(x))
    return (first + [i for i in DOMAIN if i not in changed])[:3]


def measure(name):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    before, after, entry, target = sources(name)
    plan = extract(before, after, entry, target)
    assert not plan.reason, (name, plan.reason)
    versions = []
    for new, src in enumerate((before, after)):
        normal = execute(src, entry, target, False)
        counted = execute(src, entry, target, True)
        for x in INPUTS:
            assert counted[x] == reference(name, x, new), (name, new, x, counted[x])
            assert normal[x] == (*counted[x][:2], 0)
            assert plan.reaches(x) == bool(counted[x][2]), (name, x)
        versions.append(normal)
    a, b = versions
    changed = {x for x in DOMAIN if a[x][0] != b[x][0]}
    entered = {x for x in DOMAIN if plan.reaches(x)}
    orders = {k: select(changed, p) for k, p in (("base", None), ("guard", plan))}
    output = {x for x in DOMAIN if a[x][1] != b[x][1]}
    assert output <= changed & entered
    row = dict(name=name, changed=len(changed), entered=len(entered), overlap=len(changed & entered),
               observed=len(output), masked=len((changed & entered) - output))
    for k, order in orders.items():
        row[k+"_xs"] = " ".join(map(str, order))
        for budget in (1, 3):
            row[k+str(budget)] = int(not output.isdisjoint(order[:budget]))
    summary = plan.summary()
    baseline = dict(status="known", routes=[dict(path=r["path"]) for r in summary["routes"]])
    for key, obj in (("paths", baseline), ("guards", summary)):
        payload = json.dumps(obj, separators=(",", ":"))
        row[key+"_bytes"] = len(payload.encode())
        row[key+"_tokens"] = len(enc.encode(payload))
    samples = sorted({*orders["base"], *orders["guard"]})
    evidence = dict(summary=summary, samples=[
        dict(x=x, target=[a[x][0], b[x][0]], entered=x in entered, output=[a[x][1], b[x][1]])
        for x in samples])
    return row, evidence


def report(rows):
    for group in (list(TASKS), list(EXTRA), CASES):
        selected = [r for r in rows if r["name"] in group]
        print(len(group), "pairs,", sum(bool(int(r["observed"])) for r in selected), "with changes")
        for key in ("base1", "guard1", "base3", "guard3", "paths_tokens", "guards_tokens"):
            print(key, sum(int(r[key]) for r in selected), end="  ")
        print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write only to a new directory")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--example", choices=CASES)
    args = parser.parse_args()
    root = args.out or HERE
    if args.example:
        print(json.dumps(measure(args.example), indent=2))
    else:
        if args.out or args.verify:
            records, evidence = [], {}
            for name in CASES:
                row, evidence[name] = measure(name)
                records.append(row)
            if args.out:
                root.mkdir()
                with (root/"matrix.csv").open("x", newline="") as out:
                    writer = csv.DictWriter(out, list(records[0]), lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(records)
                (root/"evidence.json").write_text(json.dumps(evidence, indent=2)+"\n")
            assert json.loads((root/"evidence.json").read_text()) == evidence
        with (root/"matrix.csv").open() as f:
            rows = list(csv.DictReader(f))
        if args.out or args.verify:
            assert rows == [{k: str(v) for k, v in r.items()} for r in records]
        report(rows)
