"""Reproducibility and visibility checks for the P3 rare review."""
import hashlib
import json
import unittest
from pathlib import Path

from trials.rare.play import CELLS, TASKS, packet, handle, feedback, bodies

HERE = Path(__file__).parent / "trials" / "rare"


class RareReview(unittest.TestCase):
    def test_schedule(self):
        for block in ("ABCDEF", "GHIJKL"):
            self.assertEqual({CELLS[id] for id in block},
                             {(m, p) for m in ("before", "after", "local") for p in (False, True)})

    def test_visibility(self):
        for k in TASKS:
            new = bodies(k)["unit"]
            self.assertNotIn(new, packet("before"))
            self.assertIn(new, packet("after"))
            self.assertIn(new, packet("local"))

    def test_freeze(self):
        log = [{"ok": True, "args": ["start"]}]
        def call(cmd, data):
            return handle(log, "before", False, [cmd], data)
        with self.assertRaises(ValueError):
            call("check", None)
        with self.assertRaises(ValueError):
            call("contract", dict.fromkeys(TASKS, [0, 0, 1]))
        log.append({"ok": True, "args": ["contract"]})
        with self.assertRaises(ValueError):
            call("contract", dict.fromkeys(TASKS, [0, 1, 2]))
        log.extend([{"ok": True, "args": ["read", k]} for k in ("jet", "dune")])
        with self.assertRaises(ValueError):
            handle(log, "before", False, ["read", "reef"], None)

    def test_replay_boundary(self):
        self.assertFalse(feedback("reef", [317, 318, 319], False)["fail"])
        self.assertEqual(feedback("reef", [830], False)["fail"], [["legacy", 830, 7, 8]])
        self.assertEqual(feedback("ford", [0], False)["fail"], [["legacy", 0, 80, 144]])
        self.assertIn("legacy", feedback("pine", [600], True)["paths"])
        self.assertNotIn("legacy", feedback("mesa", [1613], True)["paths"])

    def test_seal_and_logs(self):
        digest = hashlib.sha256((HERE/"oracle.py").read_bytes()).hexdigest()
        self.assertEqual(digest, (HERE/"oracle.sha256").read_text().split()[0])
        logs = json.loads((HERE/"sessions.json").read_text())
        self.assertEqual(logs.keys(), CELLS.keys())
        for seat, (mode, paths) in CELLS.items():
            events = logs[seat]
            self.assertEqual(events[0]["reply"], packet(mode))
            self.assertEqual(events[1]["args"], ["check" if mode == "local" else "contract"])
            report = json.loads(events[1]["reply"].splitlines()[-1])
            self.assertEqual(report.keys(), TASKS.keys())
            self.assertTrue(all(("paths" in r) == paths for r in report.values()))
            self.assertEqual(events[-1]["args"], ["final"])
            self.assertEqual(events[-1]["reply"], "OK")

    def test_full_period(self):
        from trials.rare.oracle import expected, REPAIRS
        from trials.engine import run
        from trials.tasks import render
        for name in TASKS:
            cases = [("legacy", x, expected(name, x)[1]) for x in range(2048)]
            b = bodies(name)
            fail = run(render(b), list(b), cases)["fail"]
            self.assertEqual(len(fail), 2 if name in REPAIRS else 0)
