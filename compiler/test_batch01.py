"""Checks for opt-in multi-output replay of trusted programs."""
import subprocess
import unittest

from impact.audit.verify import MAX, Failure, consume
from impact.batch.review import parse, load, inspect, contract
from impact.witness.examples import texts
from trials.tasks import render


def docs(src):
    return [s.encode() for s in src]


def job(name="output", lo=0, hi=2047, change=None):
    item = dict(entry=name, lo=lo, hi=hi)
    if change is not None:
        item["change"] = change
    return item


def manifest(*items):
    return dict(target="core", checks=list(items))


class BatchTests(unittest.TestCase):
    def test_strict_request(self):
        for item in (job(lo=-1), job(lo=True), job(hi=MAX+1), job(lo=2, hi=1),
                     job(hi=65536), job("x;"), job(change=[17, 1, 1]), job(change=[2048, 0, 1]),
                     job(change=[0, 0, False]), job(change=[0, 0, MAX+1]), job() | {"site": "any"}):
            with self.assertRaises(Failure):
                parse(manifest(item))
        for items in ([], [job(), job()], [job("a"+str(i)) for i in range(33)],
                      [job("a", hi=65535), job("b", hi=65535), job("c", hi=0)]):
            with self.assertRaises(Failure):
                parse(manifest(*items))
        with self.assertRaises(Failure):
            load('{"target":"core","target":"other","checks":[]}')
        self.assertEqual(inspect(docs(texts("double")), manifest(job()))[0], 2)

    def test_last_usize_and_wrong_old_value(self):
        raw = docs([render(dict(core=f"if x == {MAX} {{ return {n} }}\nreturn x",
                                output="return core(x)")) for n in (10, 11)])
        for old, expected in ((10, 0), (12, 1)):
            spec = manifest(job(lo=MAX, hi=MAX, change=[MAX, old, 11]))
            code, result = inspect(raw, spec, run=True)
            self.assertEqual(code, expected, result)
            self.assertEqual(result["checks"][0]["observed"]["x"], str(MAX))

    def test_frame_and_partial(self):
        spec = manifest(job(change=[463, 15, 16]), job("missing"))
        code, result = inspect(docs(texts("double")), spec, run=True)
        self.assertEqual(code, 2)
        self.assertEqual([r["status"] for r in result["checks"]], ["violation", "unknown"])
        self.assertEqual(result["checks"][0]["other_count"], 2)

    def test_shared_and_isolated(self):
        for case in ("late", "double"):
            pair = docs(texts(case))
            answer = [inspect(pair, manifest(job()), run=True, shared=shared)
                      for shared in (False, True)]
            self.assertEqual(answer[0], answer[1])
            self.assertEqual(answer[0][0], 1)
        row = answer[0][1]["checks"][0]
        self.assertEqual(row["other_count"], 3)
        self.assertEqual(row["examples"][0]["x"], "463")

    def test_restart_limit_does_not_hide_sibling(self):
        src = [render(dict(core=f"if x < 8 {{ return 0 }}\nreturn {n}",
                           first="return 10 / core(x)",
                           second="return core(x)")) for n in (1, 2)]
        code, report = inspect(docs(src), manifest(job("first", hi=8),
                                                   job("second", lo=8, hi=8)), run=True)
        self.assertEqual(code, 2)
        self.assertEqual([r["status"] for r in report["checks"]], ["unknown", "violation"])
        code, _ = inspect(docs(src), manifest(job("first", hi=7)), run=True)
        self.assertEqual(code, 0)

    def test_first_trap_and_truncated_stream(self):
        raw = docs([render(dict(core=f"return {n}",
                                output="return (core(x) + 1) + (1 / x)")) for n in (MAX, 1)])
        code, result = inspect(raw, manifest(job(hi=0)), run=True)
        self.assertEqual(code, 1, result)
        diff = result["checks"][0]["examples"][0]
        self.assertEqual((diff["before"]["trap"], diff["after"]["trap"]), ("overflow","zero divisor"))
        with self.assertRaises(Failure):
            consume(subprocess.CompletedProcess([], 0, "@7\n=2\n", ""), 7, 9)
        with self.assertRaises(Failure):
            contract(parse(manifest(job(lo=7, hi=8)))[0], [1], [1, 2])
