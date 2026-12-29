"""Synthetic 48-pair groups and exact boundaries for the one-word Wallet trial."""
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import word_score as w


def replay(folder, *, same=False, stale=False):
    refs = {k: dict(source="a"*64, object=("b" if k[-1] == "word" and not same else "c")*64,
                    text=150 if k[-1] == "word" else 100, exports="d"*64,
                    public=1 if k[-1] in w.C else 26) for k in w.keys()}
    history = {k: dict(sha="e"*64, bytes="500") for k in refs if k[-1] != "word"}
    if stale:
        history["batch", "gcc", 0, "route"]["sha"] = "f"*64

    def row(fields, *values):
        return dict(zip(fields, map(str, values), strict=True))

    def sample(line):
        _, _, task, cc, _, _, a, n, order = line
        ns = dict(stock=220, route=150, word=110).get(n, 100)
        if a == "route":
            ns = 90 if order == "AB" else 100
            if (task, cc) != ("batch", "gcc"):
                ns = 104
        if a == "join":
            ns = 105
        return row(w.tail.PAIR, *line, 100, ns, 250, 250, 10, 20)

    def observations(path):
        title, seed = path.stem.split("-")
        seed = int(seed)
        if title == "times":
            ns = dict(stock=100, join=150, route=400, word=200)
            return [row(w.tail.COST, *x, ns[x[6]], refs[x[3:7]]["object"]) for x in w.orders(seed)]
        if title == "builds":
            return [row(w.tail.BUILD, *k, seed, 10, "e"*64, 500, v["text"], 50, v["source"],
                        v["exports"], v["public"], v["object"]) for k, v in refs.items()]
        if title == "warm":
            return [row(w.tail.WARM, *k, p, seed, 10, 20, 32768) for k, p in product(refs, w.tail.PARTS)]
        assert title == "pairs"
        lines = list(w.schedule(seed))
        assert len(lines) == 27648
        return map(sample, lines)

    with patch.multiple(w, table=observations, reference=lambda _: refs, prior=lambda: history), \
            patch.object(w.tail, "environment", return_value="same"):
        return w.process(folder, folder, folder, folder/"score")


class Report(unittest.TestCase):
    def test_replay(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            result = replay(folder)
            out = folder/"score"
            self.assertEqual(json.loads((out/"result.json").read_text()), result)
            self.assertTrue(result["overall"]["all_pass"])
            self.assertTrue(result["batch"]["gcc_route_median"])
            for name, count in (("costs", 192), ("build", 16), ("cells", 1152), ("overview", 24), ("direct", 8)):
                self.assertEqual(len(w.table(out/f"{name}.csv")), count)
            for r in w.table(out/"direct.csv"):
                self.assertEqual((r["name"], r["n"]), ("word", "24"))
                if r["base"] == "join":
                    self.assertEqual(float(r["mid"]), 1.05)
                elif (r["task"], r["cc"]) == ("batch", "gcc"):
                    self.assertEqual([float(r[k]) for k in ("AB", "mid", "BA")], [.9, .95, 1.])
                else:
                    self.assertEqual(float(r["mid"]), 1.04)
            for r in w.table(out/"costs.csv"):
                if r["name"] == "word":
                    self.assertEqual((r["base"], float(r["ratio"]), float(r["to_base"])), ("route", 2., .5))

    def test_rejections(self):
        for option in ("same", "stale"):
            with self.subTest(option=option), TemporaryDirectory() as work:
                with self.assertRaises(AssertionError):
                    replay(Path(work), **{option: True})
                self.assertFalse((Path(work)/"score").exists())

    def test_balance(self):
        schedule = w.schedule

        def skewed(seed):
            for x in schedule(seed):
                yield (*x[:-1], "BA") if x[-3] == "route" else x

        # Even when the schedule and observations agree, 48 BA cannot replace 24 of each.
        with TemporaryDirectory() as work, patch.object(w, "schedule", skewed):
            with self.assertRaises(AssertionError):
                replay(Path(work))
            self.assertFalse((Path(work)/"score").exists())

    def test_gates(self):
        controls = [dict(task=t, base="inplace", name="inplace", ratio=x)
                    for t in w.tasks for x in (w.tail.LOW, w.tail.HIGH)*24]
        pairs = {(t, cc, a): dict(task=t, cc=cc, base=a, name="word", mid=w.tail.HIGH, worst=w.tail.HIGH)
                 for t, cc, a in product(w.tasks, w.CC, w.DIRECT)}
        target = pairs["batch", "gcc", "route"]
        target["mid"] = w.tail.LOW
        times = [dict(task=t, cc=cc, name="word", worst=w.tail.LIMIT, to_stock=Fraction(1, 2),
                      peak=32768, missing=False) for t, cc in product(w.tasks, w.CC)]
        prices = [dict(row, worst=2, size=Fraction(3, 2)) for row in times]

        def verdict():
            return w.decision(controls, times, list(pairs.values()), prices)["overall"]

        self.assertTrue(verdict()["all_pass"])
        for record, key, value, gate in (
                (target, "mid", .951, "direct"),
                (pairs["generate", "clang", "join"], "worst", 1.051, "direct"),
                (pairs["batch", "clang", "route"], "worst", 1.051, "direct"),
                (controls[0], "ratio", .949, "hypothesis"),
                (times[-1], "missing", True, "hypothesis"),
                (times[0], "peak", 32769, "hypothesis"),
                (times[-1], "worst", 1.101, "all_pass"),
                (times[0], "to_stock", .501, "all_pass"),
                (prices[-1], "worst", 2.001, "all_pass"),
                (prices[0], "size", 1.501, "all_pass")):
            with self.subTest(key=key), patch.dict(record, {key: value}):
                self.assertEqual(verdict(), dict(direct=gate != "direct", hypothesis=gate == "all_pass",
                                                 all_pass=False))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
