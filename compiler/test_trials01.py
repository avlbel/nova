"""Regression checks for the two P3 protocols. No model or token service required."""
import hashlib
import json
import random
import unittest

from trials import play
from trials.audit import play as audit
from trials.audit.oracle import probes, repair
from trials.engine import MAX, run
from trials.oracle import inputs, reference
from trials.score import HERE, check_log
from trials.tasks import render


class Trials(unittest.TestCase):
    def test_assignment(self):
        cells = [(m, p) for m in ("plain", "fixed", "self") for p in (False, True)]
        random.Random(3101).shuffle(cells)
        self.assertEqual(list(play.CELLS.values()), cells)
        rotation = {"plain": "self", "self": "fixed", "fixed": "plain"}
        for k, (mode, paths) in play.CELLS.items():
            self.assertEqual(audit.CELLS[k], (rotation[mode], not paths))

    def test_seals_and_sessions(self):
        for root, rules in [(HERE, play), (HERE/"audit", audit)]:
            digest = hashlib.sha256((root/"oracle.py").read_bytes()).hexdigest()
            self.assertEqual(digest, (root/"oracle.sha256").read_text().split()[0])
            logs = json.loads((root/"sessions.json").read_text())
            self.assertEqual(logs.keys(), rules.CELLS.keys())
            for k, log in logs.items():
                mode, paths = rules.CELLS[k]
                check_log(log, mode, paths, False, rules.handle)
                self.assertEqual(log[0]["reply"], rules.packet(mode))
                fb = next(r for r in log if r["args"][0] in ("first", "check"))
                for info in json.loads(fb["reply"]).values():
                    self.assertEqual("paths" in info, paths)
                with self.assertRaises(ValueError):
                    history = [dict(r, data=json.loads(r["raw"] or "null")) for r in log]
                    rules.handle(history, mode, paths, ["start"], None)

    def test_public_inputs(self):
        for k, (_, _, _, basic) in play.TASKS.items():
            self.assertTrue(set(inputs(k)).isdisjoint(x for _, x, _ in basic + play.FIXED[k]))
        for k in audit.TASKS:
            self.assertTrue({*audit.FIXED, audit.TASKS[k][-1][0]}.isdisjoint(x for x, *_ in probes(k)))

    def test_protocol(self):
        start = [{"args": ["start"], "ok": True, "data": None}]
        call = lambda log, cmd, data: play.handle(log, "self", False, [cmd], data)
        with self.assertRaises(ValueError):
            call(start, "first", reference())
        contracted = start + [{"args": ["contract"], "ok": True, "data": play.FIXED}]
        with self.assertRaises(ValueError):
            call(contracted, "contract", play.FIXED)
        submitted = contracted + [{"args": ["first"], "ok": True, "data": reference()}]
        with self.assertRaises(ValueError):
            call(submitted, "first", reference())
        with self.assertRaises(ValueError):
            play.apply_patch({}, {"boxes": {"other": "return 1"}})
        with self.assertRaises(ValueError):
            audit.handle(start, "self", False, ["read", "lab"], None)
        with self.assertRaises(ValueError):
            audit.handle(start, "self", False, ["check"], dict.fromkeys(audit.TASKS, [0, 1, MAX+1]))

    def test_reachable_safe_archive(self):
        self.assertIn("archive", audit.feedback("lab", audit.FIXED, True)["paths"])
        self.assertNotIn("archive", audit.feedback("loom", audit.FIXED, True)["paths"])
        for name in audit.TASKS:
            self.assertEqual(audit.feedback(name, [], False), {"fail": []})
            self.assertEqual(bool(audit.feedback(name, audit.FIXED, False)["fail"]), bool(repair(name)))
            bodies = audit.bodies(name)
            cases = [("archive", x, y) for x, _, y in probes(name)]
            self.assertEqual(bool(run(render(bodies), list(bodies), cases)["fail"]), bool(repair(name)))
            self.assertEqual(run(render(bodies | repair(name)), list(bodies), cases), {"fail": []})

    def test_trap(self):
        code = render({"f": "return x + 1"})
        self.assertIn("error", run(code, ["f"], [("f", 0, 1), ("f", MAX, 0)]))
