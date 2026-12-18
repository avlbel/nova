"""The research command must never turn a failed check into agreement."""
import json
from hashlib import sha256
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from impact.witness.examples import texts
from impact.witness.probe import Failure, inspect, outcome


def example(name, **kwargs):
    return inspect(*(s.encode() for s in texts(name)), **kwargs)


class WitnessTests(unittest.TestCase):
    def test_planning_has_no_driver(self):
        with patch("subprocess.run", side_effect=AssertionError):
            code, r = example("double")
            self.assertEqual((code, r["status"], r["probes"]), (0, "planned", [463, 926, 927]))
            for name in ("dependent", "bounded", "bad", "changed"):
                code, r = example(name, execute=True)
                self.assertEqual((code, r["status"]), (2, "unknown"))

    def test_known_answers(self):
        code, r = example("double", execute=True, method="split", budget=2, details=True)
        self.assertEqual((code, r["status"], r["batches"]), (0, "difference", [1, 1]))
        self.assertEqual((r["x"], r["before"], r["after"]), (463, "15", "16"))
        self.assertEqual(r["detail"]["orders"], [["463"], ["231"]])
        code, r = example("large", execute=True)
        self.assertEqual(r["before"], str(2**64-1))
        self.assertEqual(r["after"], str(2**64-2))

    def test_location_and_limits(self):
        code, r = example("between", method="packed", budget=2, execute=True)
        self.assertEqual((code, r["x"]), (0, 1))
        self.assertEqual(r["before"], dict(trap="zero divisor", site="6:8"))
        self.assertEqual(r["after"], dict(trap="zero divisor", site="2:8"))
        code, r = example("moved", execute=True)
        self.assertEqual((r["before"]["site"], r["after"]["site"]), ("6:8", "7:8"))
        for name in ("late", "unreachable", "cancel"):
            code, r = example(name, execute=True)
            self.assertEqual((code, r["status"]), (1, "inconclusive"))
            self.assertNotIn("x", r)

    def test_refuse_driver_failures(self):
        for rc, stdout, stderr in [(-signal.SIGSEGV, "", ""), (0, "01\n", ""),
                                    (0, "1\n", "warning"), (0, f"{2**64}\n", ""),
                                    (-signal.SIGABRT, "", "2:8: Nova trap: other\n")]:
            with self.assertRaises(Failure):
                outcome(subprocess.CompletedProcess([], rc, stdout, stderr))
        with patch("impact.witness.probe.compiled", side_effect=OSError("cc")):
            code, r = example("same", execute=True)
            self.assertEqual((code, r["status"]), (2, "unknown"))

    def test_files_and_exit_codes(self):
        cmd = [sys.executable, "impact/witness/probe.py"]
        with tempfile.TemporaryDirectory() as d:
            paths = [Path(d)/n for n in ("before.nova", "after.nova")]
            for name, options, status in (("renamed", ["--entry", "total", "--target", "fee"], 1),
                                          ("renamed", ["--entry", "total", "--target", "fee", "--probes", "4"], 0),
                                          ("cancel", [], 1), ("bad", [], 2)):
                data = [s.replace("\n", "\r\n").encode() for s in texts(name)]
                for path, content in zip(paths, data):
                    path.write_bytes(content)
                p = subprocess.run([*cmd, *paths, "--run", *options], capture_output=True, text=True)
                self.assertEqual((p.returncode, p.stderr), (status, ""))
                self.assertEqual(json.loads(p.stdout)["sources"], [sha256(s).hexdigest() for s in data])
                self.assertEqual([path.read_bytes() for path in paths], data)
            paths[1].write_bytes(b"\xff")
            p = subprocess.run([*cmd, *paths], capture_output=True, text=True)
            self.assertEqual((p.returncode, json.loads(p.stdout)["status"]), (2, "unknown"))

    def test_no_implicit_execution(self):
        with patch("subprocess.run", side_effect=AssertionError):
            for args in (dict(method="split"), dict(probes=0), dict(budget=1),
                         dict(method="packed", execute=True, budget=-1)):
                self.assertEqual(example("same", **args)[0], 2)

    def test_explicit_chain_support(self):
        from impact.returns import cases
        for name in cases.PRIOR + cases.EXTRA:
            a, b, entry, target = cases.sources(name)
            args = dict(entry=entry, target=target)
            direct, base = inspect(a.encode(), b.encode(), **args)
            code, r = inspect(a.encode(), b.encode(), chains=True, **args)
            self.assertEqual((code, r["status"]), (0, "planned"), name)
            if direct == 0:
                self.assertEqual(base, r)

    def test_bypass_and_zero(self):
        from trials.tasks import render
        src = [render(dict(core=f"return x % {n}", relay="return core(x % 3)",
                           output="if x == 1 || x > 3 { return 7 }\nreturn relay(x)")).encode() for n in (2, 4)]
        code, r = inspect(*src, chains=True, method="split", execute=True, details=True)
        self.assertEqual((code, r["x"], r["batches"]), (0, 2, [2]))
        items = {v["x"]: v["possible"] for v in r["detail"]["inputs"]}
        self.assertEqual(items[0], ["0"])
        self.assertEqual(items[1], [])

    def test_chain_refusals(self):
        from impact.reuse import cases
        with patch("subprocess.run", side_effect=AssertionError):
            for name in cases.NEGATIVE:
                a, b, *_ = cases.sources(name)
                code, r = inspect(a.encode(), b.encode(), execute=True, chains=True)
                self.assertEqual((code, r["status"]), (2, "unknown"), name)
