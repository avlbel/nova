"""Finite two-version test selection, including non-value outcomes."""
from unittest import TestCase
from unittest.mock import patch

from impact.recheck import review
from impact.recheck.study import ROOT, panels, read

MODULE = b"""fn fee(x:usize)->usize { return 7 / x }
fn via(x:usize)->usize { return fee(x) }
fn quote(x:usize)->usize { return via(x) }
fn stable(x:usize)->usize { return x }
"""
SPEC = {"checks": [dict(entry=k, lo=0, hi=7) for k in ("quote", "stable")]}


class Recheck(TestCase):
    def test_graph(self):
        new = MODULE.replace(b"7 / x", b"9 / x")
        with patch.object(review, "compile_one", side_effect=AssertionError):
            code, result = review.evaluate((MODULE, new), SPEC)
        self.assertEqual((code, result["status"]), (0, "plan"))
        self.assertEqual(result["entries"]["quote"]["path"], ["quote", "via", "fee"])
        self.assertEqual(result["entries"]["stable"]["action"], "reuse")
        self.assertEqual(result["edits"], {"fee": "body"})

    def test_rename_and_remove(self):
        renamed = MODULE.replace(b"fee", b"cost")
        _, info = review.evaluate((MODULE, renamed), SPEC)
        self.assertEqual(info["edits"], {"cost": "added", "fee": "removed", "via": "body"})
        self.assertEqual(info["entries"]["quote"]["path"], ["quote", "via"])
        deleted = MODULE.split(b"fn stable")[0]
        self.assertEqual(review.evaluate((MODULE, deleted), SPEC, run=True)[0], 2)

    def test_reuse_still_enforces_change(self):
        bad = {"checks": [dict(entry="stable", lo=0, hi=7, change=[3, 3, 4])]}
        code, result = review.evaluate((MODULE, MODULE), bad, run=True)
        self.assertEqual(code, 1)
        self.assertFalse(result["checks"][0]["required"])
        self.assertEqual(result["reused"], ["stable"])
        self.assertEqual((result["builds"], result["launches"]), (1, 1))

    def test_unknown(self):
        for text in (MODULE.replace(b"via(x)", b"missing(x)"),
                     MODULE.replace(b"return x }", b"while x == 0 { break }\nreturn x }"),
                     MODULE.replace(b"return x }", b"let s = \"abc\"\nreturn x }")):
            with patch.object(review, "compile_one", side_effect=AssertionError):
                self.assertEqual(review.evaluate([MODULE, text], SPEC, run=True)[0], 2)
        for spec in (None, {}, {"checks": []}, {"checks": SPEC["checks"] * 2},
                     {"checks": [dict(entry="quote", lo=False, hi=4)]}):
            self.assertEqual(review.evaluate((MODULE, MODULE), spec, run=True)[0], 2)

    def test_limits(self):
        always = MODULE.replace(b"7 / x", b"7 / 0")
        spec = {"checks": [dict(entry="quote", lo=0, hi=8)]}
        code, result = review.evaluate((always, always), spec, run=True)
        self.assertEqual(code, 2)
        self.assertIn("process limit", result["reason"])
        self.assertNotIn("reused", result)

    def test_examples(self):
        self.assertEqual([{k: str(v) for k,v in row.items()} for row in panels()],
                         read(ROOT / "panels.csv"))
