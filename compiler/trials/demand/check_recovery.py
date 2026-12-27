"""Regression checks for recorded P3 data. Never compile, run trials or write results."""
import json
import unittest
from unittest.mock import patch

import native
import score


class Recovery(unittest.TestCase):
    def setUp(self):
        guard = patch("subprocess.Popen", side_effect=RuntimeError("execution disabled"))
        guard.start()
        self.addCleanup(guard.stop)
        self.saved = score.read(score.ROOT / "scores.csv")
        self.grading = json.loads((score.ROOT / "grades.json").read_text())

    def test_scenarios(self):
        rows = [r for r,_ in score.records()]
        cells = {(r["seat"], r["task"]):r for r in rows}
        self.assertEqual(len(cells), 28)
        self.assertEqual(len(self.grading), 54)
        interrupted = cells["s11","W"]
        self.assertEqual([interrupted[k] for k in ("first","final","commands","total","charged")],
                         ["interrupted", "interrupted", 2, 698, 1265])
        self.assertEqual(cells["s11","P"]["fixed_outputs"], 1)
        _, owners = native.matrix()
        self.assertEqual((len(owners), len(set(owners.values()))), (27, 4))
        self.assertNotIn(("s11","W"), owners)
        sizes = {"original":12, "complete":10, "replacement":12, "all":14}
        for name, group, issued in score.scenarios(rows):
            n = sizes.pop(name)
            self.assertEqual(issued, {"P":n, "W":n})
            for flag in (0,1):
                block = [r for r in group if r["access"] == flag]
                wins = sum(r["final"] == "ok" for r in block)
                self.assertEqual(wins, n - int(not flag and name in ("original","all")))
                base = sum(r["total"] for r in block)
                self.assertEqual(score.prices(block, issued, wins)[2], round((base+475)/wins, 2))
                self.assertEqual(score.prices(block, issued, 0), (None, None, None))
        self.assertFalse(sizes)

    def test_missing_or_changed_scores(self):
        rows = self.saved
        for bad in (rows[1:], rows + rows[:1], rows[1:] + rows[1:2],
                    [dict(rows[0], final="wrong"), *rows[1:]]):
            with patch.object(score, "read", return_value=bad), self.assertRaises(AssertionError):
                native.matrix()

    def test_first_response(self):
        original = score.read_log

        def changed(path):
            rows = original(path)
            if path.name == "s11.jsonl" and path.parent.name == "sessions":
                first = next(r for r in rows if r["args"][0] == "first")
                first["text"] = first["text"].replace("1211", "1212")
            return rows

        with patch.object(score, "read_log", side_effect=changed), self.assertRaises(AssertionError):
            native.matrix()

    def test_incomplete(self):
        first = self.grading["s11-P-first"]
        self.grading["s11-P-first"] = dict(source=first["source"], status="incomplete")
        rows = [r for r,_ in score.rows_for(self.grading, self.saved)]
        for row in rows:
            if row["seat"] == "s11":
                self.assertEqual((row["fixed_outputs"], row["new_outputs"]), ("",""))

    def test_fingerprints(self):
        for key in ("s11-P-first", "r11-W-final"):
            with patch.dict(self.grading[key], source="0"*64), self.assertRaises(AssertionError):
                list(score.rows_for(self.grading, self.saved))
        with patch.object(score, "verify_kit", return_value="0"*64), self.assertRaises(AssertionError):
            score.checked_kit(None)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    score.sealed()
    unittest.main()
