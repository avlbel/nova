"""Independence and refusal tests for sharing within one review request."""
import unittest
from unittest.mock import patch

from impact.batch.review import inspect
from impact.batch.study import bundle
from impact.checked import Checked
from impact.witness.examples import texts
from impact.witness.routes import route
from nova01 import Compiler
from test_batch01 import docs, manifest, job


class CheckedTests(unittest.TestCase):
    def test_no_cross_request_state(self):
        old, new = texts("double")
        pair = docs([old, new])
        spec = manifest(job())
        with patch.object(Compiler, "build", side_effect=AssertionError):
            self.assertEqual(inspect(pair, spec, reuse=True)[0], 2)
        for version in (new, new.replace("return 8", "return 7"), new):
            self.assertEqual(len(version), len(new))
            raw = docs([old, version])
            base = inspect(raw, spec, run=True)
            self.assertEqual(inspect(raw, spec, run=True, reuse=True), base)
            self.assertEqual(base[0], int(version == new))

    def test_invalid_falls_back(self):
        for case in ("dependent", "late", "bounded", "bad", "changed"):
            raw = docs(texts(case))
            args = (raw, manifest(job()))
            a = inspect(*args, run=True, chains=True)
            self.assertEqual(a, inspect(*args, run=True, chains=True, reuse=True))
            self.assertEqual(a[0], 1 if case == "late" else 2)

    def test_no_mutation_on_reordering(self):
        raw, req = bundle(4)
        src = [s.decode() for s in raw]
        units = [Checked(s) for s in src]
        self.assertEqual([u.code for u in units], [Compiler(s).build(library=True) for s in src])
        for item in reversed(req["checks"]):
            args = (item["entry"], "core", True)
            self.assertEqual(route(*units, *args).plan.summary(), route(*src, *args).plan.summary())
        forward = inspect(raw, req, run=True, reuse=True)
        req["checks"].reverse()
        reverse = inspect(raw, req, run=True, reuse=True)
        self.assertEqual(forward[1]["checks"], reverse[1]["checks"][::-1])

    def test_either_source_invalid(self):
        bad = texts("bad")[1]
        for pair, reason in (((bad, "?"), "target: E_TYPE at 2:8"),
                             (("?", bad), "target: E_SYNTAX at 1:2")):
            kwargs = dict(run=True, chains=True)
            args = (docs(pair), manifest(job()))
            code, raw = inspect(*args, **kwargs)
            self.assertEqual(code, 2)
            self.assertEqual(raw["checks"][0]["reason"], reason)
            self.assertEqual(inspect(*args, reuse=True, **kwargs), (code, raw))

    def test_failure_order_and_position(self):
        from impact.audit.verify import MAX
        from trials.tasks import render
        raw = docs([render(dict(core=f"return {n}",
                                output="return (core(x) + 1) + (1 / x)")) for n in (MAX, 1)])
        for src, stop in ((raw, 0), (docs(texts("late")), 317)):
            args = (src, manifest(job(lo=stop, hi=stop)))
            base = inspect(*args, run=True)
            self.assertEqual(base[0], 1)
            self.assertEqual(inspect(*args, run=True, reuse=True), base)
