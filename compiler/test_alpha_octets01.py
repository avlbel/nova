"""A12. Only an internal read-only input may use the byte representation."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/octets"


class ByteStreams(unittest.TestCase):
    def test_receipts(self):
        for arg, file in (("--report", "report.txt"), ("--csv", "medians.csv")):
            actual = self.execute("compare.py", "results", arg)
            self.assertEqual(actual, (LAB / file).read_bytes())

    def execute(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB,
                      capture_output=True, timeout=30, check=True).stdout

    def test_refusals(self):
        self.execute("-c", """
from edges import *
from pathlib import Path
frozen = json.loads(Path("edges.jsonl").read_text().splitlines()[0])["controls"]
assert list(controls()) == frozen and len(frozen) == 23
assert generate(WC, "bytes")[1].count(b"NOVA_LIMIT(size_t)") > 0
assert b"input[i] = bytes[i]" not in generate(CRLF, "bytes")[1]
assert generate(FAULT, "bytes")[1] == regular(FAULT)
""")

    def test_schedules(self):
        self.execute("-c", """
from compare import *
assert len(assigned()) == 86
for seed in SEEDS:
    controls = list(schedule(keys(), True, seed))
    comparisons = list(schedule(keys(), False, seed))
    assert len(controls) == len(set(controls)) == 1792
    assert len(comparisons) == len(set(comparisons)) == 8640
    assert all(r[3] == r[4] for r in controls)
    assert all(r[3] != r[4] for r in comparisons)
    direct = [r for r in comparisons if r[3].endswith("-plain")]
    assert len(direct) == 18 * 2 * 32
    assert all(r[4] == r[3].removesuffix("-plain")+"-bytes" for r in direct)
""")

    def test_length_address(self):
        self.execute("-c", """
from edges import *
for value in ["&data.len", "&(data.len)"]:
    src = WC.replace("let c =", "let n = " + value + "\\n        let c =")
    assert generate(src, "bytes") == ("use", regular(src))
typed = WC.replace("let c =", "let n = data.len\\n        let c =")
assert generate(typed, "bytes")[0] == "bytes"
""")

    def test_direct_callee(self):
        self.execute("-c", """
from edges import *
for statement, args, expected in [("data()", "", "bytes"),
                                   ("data(data.len)", "n: usize", "bytes"),
                                   ("data(data)", "xs: &Array<usize>", "use"),
                                   ("data(&data.len)", "n: &usize", "use")]:
    src = f"fn data({args}) {{}}\\n" + WC.replace("let c =", statement + "\\n        let c =")
    mode, code = generate(src, "bytes")
    assert mode == expected and (code == regular(src)) == (expected == "use"), statement
""")
