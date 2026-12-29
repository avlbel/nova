"""Synthetic replay of both Wallet loops. No compiler calls or recorded timings."""
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import tail_score as r


def fixture(folder):
    meta = dict(affinity=[0], cpu="test", platform="Linux-x86_64", python="3.12",
                flags=["-std=c11", "-O3", "-march=native", "-DNOVA_CAP=16384"],
                tools=dict(gcc="gcc 14.2.0", clang="clang 19.1.7"),
                start="2026-01-01T10:00:00", end="2026-01-01T11:00:00")
    (folder/"env.json").write_text(json.dumps(meta))
    refs = {}
    for k in r.keys():
        name = k[-1]
        refs[k] = dict(source="a"*64, object=("b" if name == "join" else "c")*64,
                       text={"join": 150, "base": 120}.get(name, 100),
                       public=1 if name in r.C else 26, exports="d"*64)
    history = {k: dict(sha="e"*64, bytes="500") for k in refs if k[-1] != "join"}
    for seed in r.COMPILE:
        rows = []
        for line in r.orders(seed):
            _, i, _, t, cc, b, name, _ = line
            # Median of the four join/stock ratios is .75, ratio of medians is 2/3.
            ns = dict(stock=(100, 100, 200, 200)[i], base=200, join=100, targeted=300)[name]
            row = (*line, ns, refs[t, cc, b, name]["object"])
            rows.append(dict(zip(r.COST, row, strict=True)))
        r.save_csv(folder/f"times-{seed}.csv", rows)
    for seed in r.SEEDS:
        builds, warm, pairs = [], [], []
        for k, info in refs.items():
            builds.append(dict(zip(r.BUILD, (*k, seed, 10, "e"*64, 500, info["text"], 50,
                                             info["source"], info["exports"], info["public"],
                                             info["object"]), strict=True)))
            for part in r.PARTS:
                warm.append(dict(zip(r.WARM, (*k, part, seed, 10, 20, 100), strict=True)))
        for line in r.schedule(seed):
            _, _, t, cc, b, p, a, name, order = line
            bn = 100
            if name in ("stock", "join"):
                bn = 110 if a == "value" else 100
                if name == "stock":
                    bn *= 2
            if a == "base":
                bn = 90 if order == "AB" else 100
                if (t, cc, b, p, seed) == ("generate", "clang", 0, "wide", r.SEEDS[0]):
                    bn = 106
            pairs.append(dict(zip(r.PAIR, (*line, 100, bn, 250, 250, 20, 30), strict=True)))
        for title, rows in (("builds", builds), ("warm", warm), ("pairs", pairs)):
            r.save_csv(folder/f"{title}-{seed}.csv", rows)
    return refs, history


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.folder = Path(work.name)
        cls.refs, cls.history = fixture(cls.folder)

    def test_replay(self):
        with patch.object(r, "reference", return_value=self.refs), patch.object(r, "prior", return_value=self.history):
            out = self.folder/"score"
            result = r.process(self.folder, self.folder, self.folder, out)
            copy = self.folder/"copy"
            r.process(self.folder, self.folder, self.folder, copy)
        for f in out.iterdir():
            self.assertEqual(f.read_bytes(), (copy/f.name).read_bytes())
        self.assertEqual(json.loads((out/"result.json").read_text()), result)
        self.assertTrue(result["batch"]["all_pass"])
        self.assertTrue(result["generate"]["both_c"])
        self.assertFalse(result["generate"]["direct"])
        self.assertFalse(result["generate"]["all_pass"])
        for name, count in (("cells", 1056), ("costs", 192), ("build", 16), ("overview", 24), ("direct", 4)):
            self.assertEqual(len(r.table(out/f"{name}.csv")), count)
        for row in r.table(out/"costs.csv"):
            if row["name"] == "join":
                self.assertEqual([float(row[f]) for f in ("ratio", "to_base", "size", "size_to_base")],
                                 [.75, .5, 1.5, 1.25])
        for row in r.table(out/"direct.csv"):
            bad = (row["task"], row["cc"]) == ("generate", "clang")
            self.assertEqual(int(row["n"]), 24)
            self.assertEqual(float(row["mid"]), .95)
            self.assertEqual(int(row["above"]), int(bad))
            self.assertEqual(int(row["peak"]), 100)
            if not bad:
                self.assertEqual((float(row["AB"]), float(row["BA"])), (.9, 1.))

    def test_damage(self):
        table = r.table
        for file, field, value in (("times", "object", "f"*64), ("times", "position", 8),
                                   ("times", "ns", 0), ("builds", "sha", "f"*64), ("builds", "bytes", 501),
                                   ("builds", "source", "f"*64), ("builds", "object", "f"*64),
                                   ("builds", "public", 0), ("warm", "wall", 1),
                                   ("pairs", "order", "AA"), ("pairs", "b_ns", 0),
                                   ("pairs", "a_kib", -1), ("pairs", None, None)):
            with self.subTest(file=file, field=field):
                def corrupt(path):
                    rows = table(path)
                    if path.name.startswith(file + "-"):
                        if field is None:
                            rows.pop()
                        else:
                            rows[0][field] = str(value)
                    return rows

                with patch.object(r, "table", corrupt), self.assertRaises((AssertionError, ValueError)):
                    if file == "times":
                        r.costs(self.folder, self.refs)
                    else:
                        r.execution(self.folder, self.refs, self.history)

        def changed_binary(path):
            rows = table(path)
            if path.name == f"builds-{r.SEEDS[1]}.csv":
                next(row for row in rows if row["name"] == "join")["sha"] = "f"*64
            return rows

        with patch.object(r, "table", changed_binary), self.assertRaises(AssertionError):
            r.execution(self.folder, self.refs, self.history)
        with self.assertRaises(AssertionError):
            r.execution(self.folder, self.refs, {})

    def test_rss_includes_controls(self):
        table = r.table

        def noisy(path):
            rows = table(path)
            if path.name == f"pairs-{r.SEEDS[0]}.csv":
                first = next(x for x in rows if x["task"] == "batch" and x["a"] == "value")
                first["a_kib"] = "0"
            if path.name == f"warm-{r.SEEDS[1]}.csv":
                warm = next(x for x in rows if x["task"] == "generate" and x["name"] == "targeted")
                warm["kib"] = "32769"
            return rows

        with patch.object(r, "table", noisy):
            rows = r.execution(self.folder, self.refs, self.history)
        summary = list(r.summarize(rows, False))
        self.assertEqual([(x["task"], x["name"]) for x in summary if x["missing"]], [("batch", "value")])
        self.assertEqual([(x["task"], x["name"]) for x in summary if x["peak"] > 32768],
                         [("generate", "targeted")])

    def test_identical_objects(self):
        same = {k: dict(v, object="c"*64) for k, v in self.refs.items()}
        with patch.object(r, "reference", return_value=same), patch.object(r, "costs") as costs:
            with self.assertRaises(AssertionError):
                r.process(self.folder, self.folder, self.folder, self.folder/"identical")
            costs.assert_not_called()

    def test_thresholds(self):
        controls = [dict(task=t, base="inplace", name="inplace", ratio=x)
                    for t in r.tasks for x in (r.LOW, r.HIGH)*24]
        pairs = [dict(task=t, cc=cc, name="join", mid=r.LOW, worst=r.HIGH) for t in r.tasks for cc in r.CC]
        prices = [dict(x, worst=2, size=Fraction(3, 2)) for x in pairs]
        times = [dict(x, worst=r.LIMIT, to_stock=Fraction(1, 2), peak=32768, missing=False) for x in pairs]

        def verdict():
            result = r.decision(controls, times, pairs, prices)
            self.assertTrue(result["generate"]["all_pass"])
            return result["batch"]

        self.assertTrue(verdict()["all_pass"])
        for data, key, value, gate in ((prices, "worst", 2.001, "build"), (prices, "size", 1.501, "size"),
                                       (times, "worst", 1.101, "both_c"), (times, "to_stock", .501, "half"),
                                       (times, "missing", True, "rss"), (times, "peak", 32769, "rss"),
                                       (pairs, "mid", .951, "direct"), (pairs, "worst", 1.051, "direct"),
                                       (controls, "ratio", .949, "hypothesis")):
            with self.subTest(gate=gate, field=key), patch.dict(data[0], {key: value}):
                current = verdict()
                self.assertFalse(current[gate])
                self.assertFalse(current["all_pass"])
                self.assertEqual(current["hypothesis"], gate in ("build", "size", "both_c", "half"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
