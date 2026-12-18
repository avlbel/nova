"""Integrity checks for the two-arm P3 review."""
import hashlib
import json
import unittest
from pathlib import Path

from trials.guards.play import CELLS, TASKS, packet, summary, handle, bodies
from trials.rare.play import feedback

HERE = Path(__file__).parent / "trials" / "guards"


class GuardTrial(unittest.TestCase):
    def test_schedule(self):
        for block, reverse in (("ABCDEF", False), ("GHIJKL", True)):
            self.assertEqual(sum(CELLS[k][0] == "guards" for k in block), 3)
            self.assertTrue(all(CELLS[k][1] == reverse for k in block))

    def test_only_when_varies(self):
        for name in TASKS:
            full = summary(name, "guards")
            for route in full.get("routes", []):
                self.assertIn("when", route)
                del route["when"]
            self.assertEqual(full, summary(name, "paths"))
        for reverse in (True, False):
            a = packet("paths", reverse, False)
            self.assertEqual(a, packet("guards", reverse, False))
            self.assertEqual(a.index("arch") > a.index("hull"), reverse)
        self.assertEqual(summary("drum", "paths")["status"], "unknown")
        self.assertEqual(summary("hull", "guards")["status"], "unknown")

    def test_contract(self):
        log = [{"ok": True, "args": ["start"]}]
        with self.assertRaises(ValueError):
            handle(log, "paths", False, ["read", "flint"], None)
        with self.assertRaises(ValueError):
            handle(log, "guards", True, ["contract"], dict.fromkeys(TASKS, [0, 0, 1]))
        log.append({"ok": True, "args": ["contract"]})
        with self.assertRaises(ValueError):
            handle(log, "guards", False, ["contract"], dict.fromkeys(TASKS, [0, 1, 2]))

    def test_hidden_branch(self):
        def probe(name, xs):
            return feedback(name, xs, False, TASKS, bodies)["fail"]
        self.assertFalse(probe("coil", [11, 51, 91]))
        self.assertEqual(probe("coil", [251]), [["legacy", 251, 111, 115]])
        self.assertEqual(probe("hull", [51]), [["legacy", 51, 517, 522]])
        self.assertFalse(probe("drum", [72, 0, 2**64-1]))

    def test_seal_and_arms(self):
        digest = hashlib.sha256((HERE/"oracle.py").read_bytes()).hexdigest()
        self.assertEqual(digest, (HERE/"oracle.sha256").read_text().split()[0])
        logs = json.loads((HERE/"sessions.json").read_text())
        self.assertEqual(logs.keys(), CELLS.keys())
        for seat, (mode, reverse) in CELLS.items():
            events = logs[seat]
            self.assertEqual(events[0]["reply"], packet(mode, reverse))
            self.assertEqual(events[1]["args"], ["contract"])
            self.assertEqual(events[-1]["args"], ["final"])
            self.assertEqual(events[-1]["reply"], "OK")

    def test_controls(self):
        from trials.guards.oracle import REPAIRS, expected
        from trials.engine import run
        from trials.tasks import render
        for name in TASKS:
            cases = [("legacy", i, expected(name, i)[1]) for i in range(2048)]
            b = bodies(name)
            fail = run(render(b), list(b), cases)["fail"]
            self.assertEqual(bool(fail), name in REPAIRS)
            self.assertEqual(run(render(b | REPAIRS.get(name, {})), list(b), cases), {"fail": []})
