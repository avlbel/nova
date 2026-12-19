"""An old successful run must not authorise a new obligation or a new program."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from impact.batch.review import Cost, Failure, inspect
from impact.terms.registry import Version, packet, resolve, Session, dump
from trials.tasks import render


def spec(hi=15):
    return dict(
        target="rule", checks=[dict(entry="out", lo=0, hi=hi), dict(entry="echo", lo=0, hi=3)]
    )


def source(body="return x", relay="return rule(x)"):
    return render(
        dict(rule=body, relay=relay, out="return relay(x) % 2", echo="return rule(x) % 2")
    ).encode()


OK = source(), source("if x == 16 { return 17 }\nreturn x")


class TermsTests(unittest.TestCase):
    def setUp(self):
        self.v = Version(dump(spec()))
        self.w = Version(dump(spec(16)))
        self.ref = packet(self.v, self.v)
        self.full = packet(self.v)
        self.patch = packet(self.w, self.v)

    def test_domain_and_recovery(self):
        session = Session()
        self.assertEqual(session.check(OK, self.v, self.full)[0], 0)
        self.assertEqual(session.check(OK, self.w, self.ref)[0], 2)
        self.assertEqual(session.check(OK, self.w, self.full)[0], 2)
        self.assertEqual(
            session.check(OK, self.w, self.patch), inspect(OK, spec(16), run=True, chains=True)
        )
        self.assertEqual(session.check(OK, self.w, packet(self.w, self.w))[0], 1)
        self.assertEqual(session.check(OK, self.v, self.ref)[0], 2)
        self.assertEqual(session.check(OK, self.v, self.full)[0], 0)

    def test_exact_inputs(self):
        session = Session()
        code, result = session.check(OK, self.v, self.full)
        result["checks"].clear()
        cost = Cost()
        self.assertTrue(session.check(OK, self.v, self.ref, cost=cost)[1]["checks"])
        self.assertEqual(cost.builds, 0)
        self.assertEqual(session.check(OK, self.v, self.ref, run=False)[0], 2)
        changed = source(relay="return rule(x + 16)")
        for raw in (
            (source("return x + 1"), OK[1]),
            (OK[1], OK[0]),
            (OK[0], OK[1] + b"\n"),
            (changed, source("if x == 16 { return 17 }\nreturn x", relay="return rule(x + 16)")),
        ):
            cost = Cost()
            self.assertEqual(
                session.check(raw, self.v, self.ref, cost=cost),
                inspect(raw, spec(), run=True, chains=True),
            )
            self.assertGreater(cost.builds, 0)

    def test_reject_stale_and_malformed(self):
        for s in (
            spec(16),
            spec() | {"target": "other"},
            spec() | {"checks": spec()["checks"][::-1]},
            spec() | {"checks": spec()["checks"][:1]},
            spec() | {"checks": spec()["checks"] + [dict(entry="added", lo=2, hi=3)]},
        ):
            current = Version(dump(s))
            with self.assertRaises(Failure):
                resolve(current, self.ref, self.v)
            self.assertEqual(resolve(current, packet(current, self.v), self.v), current)
        for msg in (
            self.ref,
            self.patch,
            "{",
            "null",
            "[]",
            '{"use":0,"use":0}',
            dump({"use": self.v.key, "row": False, "set": spec()["checks"][0]}),
        ):
            with self.assertRaises(Failure):
                resolve(self.v, msg, None)
        for invalid in ("[]", '{"target":"rule","target":"rule","checks":[]}', dump(spec(False))):
            with self.assertRaises(Failure):
                Version(invalid)

    def test_transition_and_unknown(self):
        s = deepcopy(spec())
        s["checks"][0]["change"] = [15, 1, 0]
        v = Version(dump(s))
        session = Session()
        self.assertEqual(session.check(OK, self.v, self.full)[0], 0)
        self.assertEqual(session.check(OK, v, self.ref)[0], 2)
        self.assertEqual(session.check(OK, v, packet(v, self.v))[0], 1)
        partial = spec()
        partial["checks"][0]["entry"] = "missing"
        missing = Version(dump(partial))
        with patch("impact.terms.registry.inspect", wraps=inspect) as real:
            for _ in range(2):
                self.assertEqual(session.check(OK, missing, packet(missing))[0], 2)
            self.assertEqual(real.call_count, 2)

    def test_graph_requires_fresh_proof(self):
        session = Session()
        self.assertEqual(session.check(OK, self.v, self.full)[0], 0)
        raw = tuple(
            s.replace(b"return rule(x)\n}\nfn out", b"return rule(x + 1)\n}\nfn out") for s in OK
        )
        code, report = session.check(raw, self.v, self.ref)
        self.assertEqual(code, 2)
        self.assertIn("overflow", report["checks"][0]["reason"])
        self.assertEqual(report["checks"][1]["status"], "matches-on-domain")
        bounded = tuple(s.replace(b"rule(x + 1)", b"rule(x % 16 + 1)") for s in raw)
        code, report = session.check(bounded, self.v, self.ref)
        self.assertEqual(code, 1)
        self.assertEqual(report["checks"][0]["examples"][0]["x"], "15")

    def test_first_stop_and_location(self):
        from impact.audit.verify import MAX

        term = Version(dump(dict(target="core", checks=[dict(entry="out", lo=0, hi=0)])))

        def src(n):
            return render(dict(core=f"return {n}", out="return (core(x) + 1) + (1 / x)")).encode()

        raw = (src(MAX), src(MAX))
        session = Session()
        self.assertEqual(session.check(raw, term, packet(term))[0], 0)
        for right, expected in [(src(1), "zero divisor"), (b"\n" + src(MAX), "overflow")]:
            code, report = session.check((raw[0], right), term, packet(term, term))
            self.assertEqual(code, 1)
            diff = report["checks"][0]["examples"][0]
            self.assertEqual(diff["before"]["trap"], "overflow")
            self.assertEqual(diff["after"]["trap"], expected)
            self.assertNotEqual(diff["before"]["site"], diff["after"]["site"])

    def test_malformed_delta(self):
        for invalid in (False, 0.0, 2, -1, "1"):
            with self.assertRaises(Failure):
                resolve(
                    self.w,
                    dump(dict(use=self.v.key, row=invalid, update=spec(16)["checks"][0])),
                    self.v,
                )
        for msg in ("null", dump({"use": self.v.key, "new": 1}), self.patch.replace("16", "false")):
            with self.assertRaises(Failure):
                resolve(self.w, msg, self.v)
        self.assertEqual(Version(dump(spec()).replace(":", ": ")), self.v)
