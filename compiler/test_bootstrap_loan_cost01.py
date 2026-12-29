"""Schedule, archive and measurement controls without running native code."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LoanCost(TestCase):
    def run_script(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=LIB, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_schedule(self):
        self.run_script(r"""
from collections import Counter
import loan_cost as c

assert tuple(c.SEEDS.values()) == (28251, 28252)
for seed in c.SEEDS.values():
    keys = list(c.schedule(seed))
    assert Counter(k[0] for k in keys) == {i: 208 for i in range(128)}
    assert len({k[:-1] for k in keys}) == len(keys)
    counts = Counter(k[1:] for k in keys)
    assert len(counts) == 416 and set(counts.values()) == {64}
    rows = [c.FIELDS, *([*map(str, k), "10", "11", "100", "110"] for k in keys)]
    groups = c.read_rows(iter(rows), seed)
    assert len(groups) == 208
    assert c.assess(next(iter(groups.values())), [("AB", 10, 10, 100, 100),
                                                   ("BA", 10, 10, 100, 100)] * 64)[1] == "pass"

def reject(rows, seed=28252):
    try:
        c.read_rows(iter(rows), seed)
    except (AssertionError, ValueError):
        return
    raise AssertionError("invalid rows accepted")

reject(rows, 28251)
reject(rows[:-1])
reject(rows + [rows[-1]])
reject([rows[0], rows[2], rows[1], *rows[3:]])
for column, text in ((3, "owner-gcc"), (4, "array"), (5, "AA"),
                     (6, "0"), (7, ""), (8, "03"), (9, "-2")):
    row = rows[1].copy()
    row[column] = text
    reject([rows[0], row, *rows[2:]])
""")

    def test_logical_sides(self):
        self.run_script(r"""
from pathlib import Path
import loan_cost as c
tag = "owner-gcc-plain"
kits = {(tag, s): Path(s) for s in "AB"}
paths = {("emit", "parser"): (Path("parser"), (c.FLAG,))}
replies = {("owner", "emit", "parser"): (0, b"C", b"")}
def measure(pair, order):
    return c.measure(None, kits, paths, replies, (0, "emit", "parser", tag, pair, order))[-4:]

seen = []
reply = (0, b"C", b"")
def sample(root, exe, src, args):
    assert args == (c.FLAG,) and src == Path("parser")
    seen.append(str(exe))
    return len(seen), 20 + len(seen), reply

c.sample = sample
assert measure("action", "AB") == (1, 2, 21, 22)
assert measure("action", "BA") == (4, 3, 24, 23)
assert measure("control", "BA") == (6, 5, 26, 25)
assert seen == ["A/emit", "B/emit", "B/emit", "A/emit", "A/emit", "A/emit"]
for reply in ((2, b"C", b""), (0, b"D", b""), (0, b"C", b"err")):
    try:
        measure("action", "BA")
    except AssertionError:
        continue
    raise AssertionError("accepted wrong answer")
""")

    def test_archive(self):
        self.run_script(r"""
import contextlib
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import loan_cost as c

inputs, outputs = c.references()
builds = c.identities()
assert len(outputs) == 26 and len(builds) == 8
c.sources = lambda rev: {"compiler_tree": rev}
with TemporaryDirectory() as work:
    parent = Path(work)
    for name, seed in c.SEEDS.items():
        folder = parent / name
        folder.mkdir()
        raw = folder / "raw.csv"
        with raw.open("w", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(c.FIELDS)
            for key in c.schedule(seed):
                writer.writerow((*key, 10, 10, 200, 200))
        record = folder / "manifest.json"
        meta = dict(cpu=[0], model="fixture", system="Linux-x86_64", python="3.12",
                    libc=["fixture", "1"], cc=["gcc", "clang"], seed=seed, base=c.BASE,
                    revision="abc", sources=c.sources("abc"), inputs=inputs, stdout=outputs,
                    builds=builds, meter=c.stamp(b"fixture"), raw=c.stamp(raw.read_bytes()))
        record.write_text(json.dumps(meta))
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        c.report(parent, True)
    assert text.getvalue().count("passed 104 / 104") == 2
    assert text.getvalue().endswith("both series pass\n")
    for field in ("raw", "seed", "inputs", "sources", "meter", "stdout", "builds", "cpu"):
        record.write_text(json.dumps({**meta, field: []}))
        try:
            c.read(folder, seed)
        except (AssertionError, ValueError):
            continue
        raise AssertionError("altered manifest accepted")
""")
