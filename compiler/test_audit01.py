"""A trap consumes exactly the outstanding input. No verdict from a partial replay."""
import signal
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from impact.audit.verify import inspect, consume, execute
from impact.returns.effects import Trap
from impact.witness.examples import texts
from impact.witness.probe import Failure
from trials.tasks import render


def process(out, code=0, err=""):
    return CompletedProcess([], code, out, err)


ERR = "2:8: Nova trap: zero divisor\n"
ABORT = -signal.SIGABRT


class AuditTests(unittest.TestCase):
    def test_strict_prefix(self):
        self.assertEqual(consume(process("@8\n=3\n@9\n", ABORT, ERR), 8, 11),
                         [3, Trap("zero divisor", "2:8")])
        self.assertEqual(consume(process("@8\n=3\n@9\n=5\n"), 8, 10), [3, 5])
        for bad in (process("@8\n=0\n"), process("@8\n=0\n", ABORT, ERR),
                    process("@8\n", ABORT, ERR+"extra\n"), process("@8\n", -9, ERR),
                    process("@8\n=0\n@9\n=2\n", 0, ERR), process("@8\n@8\n", ABORT, ERR),
                    process("@9\n", ABORT, ERR), process("@8", ABORT, ERR),
                    process("@8\n=18446744073709551616\n@9\n", ABORT, ERR),
                    process("@8\n=0\n@9\n=0\n@10\n", ABORT, ERR),
                    process("@8\n=0\n@9\n=0"), process("", ABORT, ERR)):
            with self.subTest(bad=bad), self.assertRaises(Failure):
                consume(bad, 8, 10)

    def test_rare_stop(self):
        raw = [s.encode() for s in texts("late")]
        code, r = inspect(*raw, run=True)
        self.assertEqual((code, r["status"], r["x"], r["changed"]), (0, "difference", 317, 1))
        self.assertEqual((r["before"]["site"], r["after"]["site"]), ("7:8", "8:8"))
        self.assertEqual(r["processes"], [2, 2])

    def test_no_execution_or_unsupported(self):
        with patch("impact.audit.verify.execute") as native:
            for name, run in (("late", False), ("dependent", True), ("bad", True)):
                code, r = inspect(*(s.encode() for s in texts(name)), run=run, chains=True)
                self.assertEqual((code, r["status"]), (2, "unknown"))
            native.assert_not_called()

    def test_exact_limit_and_refusal(self):
        def source(n):
            return render(dict(core=f"if x < {n} {{ return 0 }}\nreturn 1",
                               output="return 1 / core(x)"))
        values, count = execute(source(7), "output")
        self.assertEqual((count, len(values)), (8, 2048))
        self.assertTrue(all(isinstance(v, Trap) for v in values[:7]))
        self.assertTrue(all(v == 1 for v in values[7:]))
        code, r = inspect(source(0).encode(), source(8).encode(), run=True)
        self.assertEqual((code, r["status"]), (2, "unknown"))
        self.assertNotIn("changed", r)

    def test_only_bounded_agreement(self):
        code, r = inspect(*(s.encode() for s in texts("unreachable")), run=True)
        self.assertEqual((code, r["status"], r["changed"]), (1, "same-on-domain", 0))
        self.assertEqual(r["processes"], [1, 1])
        self.assertNotIn("x", r)

    def test_file_protocol(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        import subprocess
        import sys
        import tempfile
        from impact.audit import verify

        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder)/f"{n}.nova" for n in (1, 2)]
            raw = [s.encode() for s in texts("renamed")]
            for path, data in zip(paths, raw):
                path.write_bytes(data)
            command = [sys.executable, verify.__file__, *paths, "--entry", "total", "--target", "fee"]
            for flags, code in (([], 2), (["--run"], 0)):
                p = subprocess.run(command+flags, text=True, capture_output=True, timeout=40)
                self.assertEqual((p.returncode, p.stderr), (code, ""))
                r = json.loads(p.stdout)
                self.assertEqual(r["sources"], [sha256(s).hexdigest() for s in raw])
                self.assertEqual([path.read_bytes() for path in paths], raw)
                if flags:
                    self.assertEqual((r["x"], r["before"], r["after"]), (3, "1", "4"))
                else:
                    self.assertEqual(r["status"], "unknown")

    def test_last_input_and_order(self):
        from impact.audit.verify import summarize
        from impact.guards.study import DOMAIN
        left = list(DOMAIN)
        right = left.copy()
        right[-1] = Trap("overflow", "7:1")
        code, r = summarize((left, 1), (right, 1))
        self.assertEqual((code, r["x"], r["changed"]), (0, 2047, 1))
        self.assertEqual(r["after"], {"trap": "overflow", "site": "7:1"})
        with self.assertRaises(Failure):
            summarize((left, 1), (right[:-1], 1))
