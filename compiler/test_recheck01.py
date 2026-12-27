"""Finite two-version test selection, including non-value outcomes."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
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

    def test_move(self):
        raw = MODULE, b"\n" + MODULE
        _, ticket = review.evaluate(raw, SPEC, reuse_values=True)
        self.assertEqual(ticket["entries"]["quote"]["action"], "if-numeric")
        code, result = review.evaluate(raw, SPEC, run=True, reuse_values=True)
        self.assertEqual(code, 1)
        self.assertEqual(result["reused"], ["stable"])
        self.assertEqual(result["checks"][0]["other_count"], 1)
        safe = {"checks": [dict(entry="quote", lo=1, hi=7)]}
        _, result = review.evaluate(raw, safe, run=True, reuse_values=True)
        self.assertEqual(result["reused"], ["quote"])
        self.assertEqual(result["builds"], 1)

    def test_position_cannot_mask_new_trap(self):
        raw = MODULE, b"\n" + MODULE.replace(b"7 / x", b"7 / (x - 1)")
        spec = {"checks": [dict(entry="quote", lo=1, hi=7)]}
        code, result = review.evaluate(raw, spec, run=True, reuse_values=True)
        self.assertEqual(code, 1)
        self.assertEqual(result["reused"], [])
        self.assertEqual(result["checks"][0]["examples"][0]["after"]["trap"], "zero divisor")
        self.assertEqual(result["plan"]["entries"]["quote"]["path"], ["quote", "via", "fee"])

    def test_move_and_required_change(self):
        spec = {"checks": [dict(entry="stable", lo=1, hi=7, change=[2, 2, 3])]}
        code, answer = review.evaluate((MODULE, b"\n" + MODULE), spec, run=True, reuse_values=True)
        self.assertEqual(code, 1)
        self.assertEqual(answer["reused"], ["stable"])
        self.assertFalse(answer["checks"][0]["required"])

    def test_inferred_reference(self):
        new = MODULE + b"fn helper(x:usize)->usize { let p = &x\n return x }"
        code, result = review.evaluate([MODULE, new], SPEC)
        self.assertEqual((code, result["status"]), (2, "unknown"))
        self.assertIn("unary", result["reason"])

    def test_related_and_path(self):
        from impact.recheck.compact import render
        raw = (MODULE, MODULE.replace(b"fee", b"cost").replace(b"7 / x", b"8 / x"))
        code, result = review.evaluate(raw, SPEC, run=True, related=True)
        self.assertEqual(code, 1)
        plain = render({k: v for k, v in result.items() if k != "related"})
        self.assertNotIn("fn ", plain)
        self.assertNotIn("по вызовам", plain)
        self.assertIn("quote → via", render(result, paths=True))
        report = render(result)
        for name in ("fee", "cost", "via", "quote"):
            self.assertIn("fn " + name + "(", report)
        self.assertEqual(report.count("fn quote("), 1)
        self.assertEqual(report.count("fn via("), 2)
        self.assertNotIn("fn stable", report)
        self.assertIn("stable 0..7", report)
        self.assertEqual(result["related"]["omitted"], 0)

    def test_no_related_on_success_or_unknown(self):
        for new, code in ((MODULE, 0), (b"???", 2)):
            answer, result = review.evaluate((MODULE, new), SPEC, run=True, related=True)
            self.assertEqual(answer, code)
            self.assertNotIn("related", result)

    def test_related_tokens_and_budget(self):
        from impact.recheck.compact import definitions, context
        text = ("// fn hidden() {\r\nfn f(x:usize)->usize { if x == 3 { return x }"
                " // } fn g() {\r\nreturn 1 }\rfn g(x:usize)->usize {return 8}")
        body = definitions(text, {"f"})
        self.assertEqual(body, {"f": "fn f(x:usize)->usize { if x == 3 { return x }\nreturn 1 }"})
        graph = {"f": set(), "g": set()}
        both = [text.encode()] * 2
        report = context(both, [graph]*2, ["g", "f"], count=1)
        self.assertEqual(report["omitted"], 1)
        self.assertIn("fn g(", report["text"])
        self.assertNotIn("fn f(", report["text"])
        report = context(both, [graph]*2, ["f", "g"], size=8)
        self.assertEqual(report, {"text": "", "omitted": 2})

    def test_terminal(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            paths = [folder / x for x in ("before", "after", "checks")]
            paths[0].write_bytes(MODULE)
            paths[1].write_bytes(MODULE.replace(b"7 / x", b"9 / x"))
            paths[2].write_text(json.dumps(SPEC))

            def command(*args):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), patch("sys.argv", ["review", *map(str, paths), *args]):
                    status = review.main()
                return status, out.getvalue()

            code, plan = command()
            self.assertEqual((code, json.loads(plan)["status"]), (0, "plan"))
            self.assertNotIn("fn ", command("--brief")[1])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                command("--related")
            self.assertEqual(exc.exception.code, 2)
            code, short = command("--brief", "--run")
            self.assertEqual(code, 1)
            self.assertNotIn("fn ", short)
            code, details = command("--brief", "--run", "--paths", "--related")
            self.assertEqual(code, 1)
            self.assertTrue(details.startswith(short))
            self.assertIn("quote → via → fee", details)
            self.assertIn("fn fee(", details)
            self.assertNotIn("fn stable", details)
            self.assertEqual(json.loads(command("--run", "--full")[1])["reused"], [])
            paths[2].write_text('{"checks":[], "checks":[]}')
            self.assertEqual(command("--run", "--brief", "--related")[0], 2)

    def test_no_partial_observations(self):
        seen = {}
        new = MODULE.replace(b"7 / x", b"9 / x")
        with patch.object(review, "observe", side_effect=[list(range(8)), list(range(8)),
                                                         review.Failure("interrupted")]):
            code, result = review.evaluate((MODULE, new), SPEC, run=True, observations=seen, related=True)
        self.assertEqual(code, 2)
        self.assertEqual(seen, {})
        self.assertNotIn("checks", result)
        self.assertNotIn("related", result)
