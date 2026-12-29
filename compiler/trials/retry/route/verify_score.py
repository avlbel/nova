"""Synthetic full-schedule replay for the two different direct criteria."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import route_score as r


def fixture(folder):
    meta = dict(affinity=[0], cpu="test", platform="Linux-x86_64", python="3.12",
                flags=["-std=c11", "-O3", "-march=native", "-DNOVA_CAP=16384"],
                tools=dict(gcc="gcc 14.2.0", clang="clang 19.1.7"),
                start="2026-01-01T10:00:00", end="2026-01-01T11:00:00")
    (folder/"env.json").write_text(json.dumps(meta))
    refs = {k: dict(source="a"*64, object=("b" if k[-1] == "route" else "c")*64,
                    text=150 if k[-1] == "route" else 100,
                    public=1 if k[-1] in r.C else 26, exports="d"*64) for k in r.keys()}
    history = {k: dict(sha="e"*64, bytes="500") for k in refs if k[-1] != "route"}

    def save(name, fields, values):
        r.save_csv(folder/name, [dict(zip(fields, line, strict=True)) for line in values])

    # The old join exceeds the build and execution limits. Only route is scored.
    ns = dict(stock=100, base=150, join=300, route=200)
    for seed in r.COMPILE:
        save(f"times-{seed}.csv", r.tail.COST,
             ((*line, ns[line[6]], refs[line[3:7]]["object"]) for line in r.orders(seed)))
    for seed in r.SEEDS:
        save(f"builds-{seed}.csv", r.tail.BUILD,
             ((*k, seed, 10, "e"*64, 500, v["text"], 50, v["source"], v["exports"], v["public"],
               v["object"]) for k, v in refs.items()))
        save(f"warm-{seed}.csv", r.tail.WARM,
             ((*k, p, seed, 10, 20, 100) for k in refs for p in r.tail.PARTS))
        pairs = []
        for line in r.schedule(seed):
            _, _, t, cc, b, p, a, n, order = line
            bn = dict(stock=220, base=100, join=150, route=110).get(n, 100)
            if a == "join":
                bn = 90 if order == "AB" else 100
            if a == "base":
                bn = 105
                if (t, cc, b, p, seed) == ("generate", "clang", 0, "wide", r.SEEDS[0]):
                    bn = 106
            pairs.append((*line, 100, bn, 250, 250, 20, 30))
        save(f"pairs-{seed}.csv", r.tail.PAIR, pairs)
    return refs, history


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.folder = Path(work.name)
        cls.refs, cls.history = fixture(cls.folder)

    def replay(self, dest):
        with patch.object(r, "reference", return_value=self.refs), patch.object(r, "prior", return_value=self.history):
            return r.process(self.folder, self.folder, self.folder, self.folder/dest)

    def test_replay(self):
        result = self.replay("score")
        out = self.folder/"score"
        self.assertTrue(result["batch"]["all_pass"])
        self.assertTrue(result["generate"]["join_median"] and result["generate"]["join_max"])
        self.assertFalse(result["generate"]["base_max"])
        self.assertFalse(result["generate"]["direct"])
        self.assertFalse(result["generate"]["all_pass"])
        for name, count in (("costs", 192), ("build", 16), ("cells", 1152), ("overview", 24), ("direct", 8)):
            self.assertEqual(len(r.table(out/f"{name}.csv")), count)
        for row in r.table(out/"direct.csv"):
            self.assertEqual((row["n"], row["name"]), ("24", "route"))
            if row["base"] == "join":
                self.assertEqual([float(row[k]) for k in ("AB", "mid", "BA")], [.9, .95, 1.])
            else:
                self.assertEqual(float(row["mid"]), 1.05)
                self.assertEqual(int(row["above"]), int((row["task"], row["cc"]) == ("generate", "clang")))
        self.replay("repeat")
        for file in out.iterdir():
            self.assertEqual(file.read_bytes(), (self.folder/"repeat"/file.name).read_bytes())

    def test_join_limits(self):
        table = r.table
        for kind in ("median", "max"):
            def damage(path):
                rows = table(path)
                if path.name.startswith("pairs-"):
                    for row in rows:
                        if (row["a"], row["task"], row["cc"]) == ("join", "batch", "gcc"):
                            if kind == "median":
                                row["b_ns"] = "96"
                            elif row["block"] == "0":
                                row["b_ns"] = "106"
                return rows

            with self.subTest(kind=kind), patch.object(r, "table", damage):
                verdict = self.replay(kind)["batch"]
                self.assertFalse(verdict["join_" + kind])
                self.assertTrue(verdict["join_max" if kind == "median" else "join_median"])
                self.assertTrue(verdict["base_max"])
                self.assertFalse(verdict["hypothesis"])

    def test_controls_and_transfer(self):
        table = r.table

        def noisy(path):
            rows = table(path)
            if path.name.startswith("pairs-"):
                # The only missing RSS belongs to arm A in a new direct pair.
                next(x for x in rows if x["task"] == "batch" and x["a"] == "join")["a_kib"] = "0"
                for x in rows:
                    if x["task"] != "generate":
                        continue
                    if x["a"] == "base":
                        x["b_ns"] = "105"
                    if x["a"] == "value" and x["b"] in ("stock", "route"):
                        x["b_ns"] = "222" if x["b"] == "stock" else "111"
            return rows

        with patch.object(r, "table", noisy):
            result = self.replay("controls")
        self.assertTrue(result["batch"]["direct"])
        self.assertFalse(result["batch"]["rss"])
        self.assertFalse(result["batch"]["hypothesis"])
        self.assertTrue(result["generate"]["hypothesis"])
        self.assertTrue(result["generate"]["half"])
        self.assertFalse(result["generate"]["both_c"])
        self.assertFalse(result["generate"]["all_pass"])

    def test_damage(self):
        table = r.table
        for kind in ("history", "binary", "order", "missing"):
            def damage(path):
                rows = table(path)
                if kind == "history" and path.name.startswith("builds-"):
                    next(x for x in rows if x["name"] == "join")["sha"] = "f"*64
                if kind == "binary" and path.name == f"builds-{r.SEEDS[1]}.csv":
                    next(x for x in rows if x["name"] == "route")["sha"] = "f"*64
                if path.name.startswith("pairs-"):
                    if kind == "order":
                        next(x for x in rows if x["a"] == "join" and x["order"] == "AB")["order"] = "BA"
                    if kind == "missing":
                        rows.remove(next(x for x in rows if x["a"] == "base"))
                return rows

            with self.subTest(kind=kind), patch.object(r, "table", damage), self.assertRaises((AssertionError, ValueError)):
                self.replay(kind)
            self.assertFalse((self.folder/kind).exists())

    def test_identical_to_join(self):
        same = {k: dict(v, object="b"*64) if k[-1] == "join" else v for k, v in self.refs.items()}
        with patch.object(self, "refs", same), patch.object(r.tail, "costs") as costs:
            with self.assertRaises(AssertionError):
                self.replay("identical")
            costs.assert_not_called()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
