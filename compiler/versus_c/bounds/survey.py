"""Frozen program inventory. Check C output and count decisions by static site."""

import csv
import hashlib
import subprocess as sp
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ir01 import optimize
from nova01 import Compiler, Error
from versus_c.bounds.proof import decisions, generate
from versus_c.count.measure import write
from versus_c.count.proof import generate as p1
from versus_c.frozen import source as frozen_source
from versus_c.stream.survey import corpus


def sources():
    texts = {name: src for group, name, src in corpus() if group in ("file", "assembly")}
    with (HERE / "corpus.csv").open() as f:
        for record in csv.DictReader(f):
            name = record["source"]
            src = frozen_source(name, texts)
            assert hashlib.sha256(src.encode()).hexdigest() == record["sha256"], name
            yield record["group"], name, src


def survey():
    for group, name, src in sources():
        try:
            normal = Compiler(src).build(True)
        except Error as exc:
            yield [group, name, exc.code, 0, 0, 0, 0, 0, ""]
            continue
        compiler, graphs = optimize(src)
        findings = [(k, op.site, reason) for k, ir in graphs.items()
                    for op, reason in decisions(ir)]
        selected = [(k, pos) for k, pos, r in findings if r == "bound"]
        variants = {normal}
        for stream in (False, True):
            raw = (optimize(src, stream=True)[0] if stream else compiler).build(True)
            old, before = p1(src, stream=stream)
            code, sites = generate(src, stream=stream)
            assert not before and old == raw
            assert sites == selected
            # Verify that only the specified overflow checks disappear.
            lines = raw.splitlines(keepends=True)
            removed = set()
            for i, line in enumerate(lines):
                if line.startswith("check(") and ',"overflow","' in line:
                    pos = line.split('"')[-2]
                    if any(site == pos for _, site in sites):
                        lines[i] = "\n"
                        removed.add(pos)
            assert removed == {pos for _, pos in sites} and "".join(lines) == code, name
            variants.update((raw, code))
        for code in sorted(variants):
            sp.run(["cc", "-std=c11", "-x", "c", "-fsyntax-only", "-"],
                   input=code, text=True, check=True)
        yield [group, name, "ok", len(graphs), len(findings),
               sum(r == "ir" for _, _, r in findings), len(set(k for k, _ in selected)),
               len(selected), " ".join(f"{k}@{pos}={r}" for k, pos, r in findings)]


def report(rows):
    for group in ("file", "extra", "assembly"):
        subset = [r for r in rows if r[0] == group]
        print(group, len(subset), Counter(r[2] for r in subset),
              [sum(map(int, col)) for col in list(zip(*subset))[3:8]])
        print(Counter(x.split("=")[-1] for r in subset for x in r[-1].split()))


if __name__ == "__main__":
    result = list(survey())
    if len(sys.argv) == 2:
        write(Path(sys.argv[1]), "group source status functions units ir hit_functions bound decisions", result)
    else:
        with (HERE / "survey.csv").open() as f:
            assert list(csv.reader(f))[1:] == [list(map(str, r)) for r in result]
    report(result)
