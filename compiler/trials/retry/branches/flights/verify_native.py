"""Small regression cases for the private Flights harness, no runtime benchmark."""
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bench import assess, controls, verify
import measure
from regroup import regroup
from oracle import EXAMPLE, OUTPUT, PARTS, frame


class Frames(unittest.TestCase):
    def test_examples(self):
        for shift, nonzero in (
            (0, {0:20000,1:1000,47:1,48:1,72:1,73:1}),
            (5, {5:20000,6:1000,28:1,53:1,77:1,78:1}),
        ):
            _, answer = frame(EXAMPLE, [0]*96, shift)
            self.assertEqual(OUTPUT.unpack(answer), tuple(nonzero.get(i,0) for i in range(96)))

    def test_nonzero(self):
        initial = list(range(96))
        expected = list(initial)
        rows = [(19,m) for m in (0,499,500,999,1000,20000)]
        for i, inc in [(0,21000),(24,2),(48,2),(72,2)]:
            expected[i] += inc
        self.assertEqual(frame([], initial, 5)[1], OUTPUT.pack(*initial))
        self.assertEqual(frame(rows, initial, 5)[1], OUTPUT.pack(*expected))

    def test_bad_reply(self):
        _, good = frame(EXAMPLE, [0]*96, 5)
        for data, status, err in (
            (good, 0, b""), (bytes(8)+good, 1, b""), (bytes(8)+good, 0, b"x"),
            (bytes(8)+good[:-1]+b"x", 0, b""),
        ):
            process = sp.CompletedProcess([], status, stdout=data, stderr=err)
            with patch.object(sp, "run", return_value=process):
                self.assertFalse(verify("test", 5, public=True)["ok"])

    def test_wrong_version(self):
        for shift in (0,5):
            c = dict(controls(shift))["nested"]
            self.assertTrue(assess(c, shift, public=True)["ok"])
            self.assertFalse(assess(c, 5-shift, public=True)["ok"])


class Schedule(unittest.TestCase):
    def test_grouping(self):
        def fake_build(root, name, cc, code):
            exe = root / "fake"
            exe.write_text((code if code else name)+cc)
            return exe, dict(driver_ns=1, unit_ns=1, link_ns=1)

        items = dict.fromkeys(measure.MANUAL)
        items.update(n0="a", n1="a", n2="b")
        with TemporaryDirectory() as work, patch.object(measure, "sample", return_value=(10,20,4096)), \
             patch.object(measure, "meter"), patch.object(measure, "compile_c", side_effect=fake_build):
            out = Path(work)
            for seed in measure.SEEDS:
                dest = out / str(seed)
                dest.mkdir()
                measure.series(seed, out, dest, dict.fromkeys(PARTS), items)
            stats, rows, valid = measure.cells(out)
            self.assertTrue(all(valid.values()))
            self.assertEqual(len(stats), 48)
            self.assertEqual(len(rows), 16)
            for r in stats:
                self.assertEqual(r["pairs"], 60 if r["names"] == "n0+n1" else 30)
                self.assertEqual((r["ab"], r["ba"]), (1,1))
            for r in rows:
                self.assertEqual((r["peak"],r["worst"],r["orders"]), (4096,1,1))
            file = out / f"pairs-{measure.SEEDS[-1]}.csv"
            saved = measure.table(file)
            for item in saved:
                if item["name"] == "n1":
                    item["b_kib"] = "64000"
                    item["b_ns"] = "20"
            file.unlink()
            measure.save_csv(file, saved)
            _, full, _ = measure.cells(out)
            self.assertTrue(all(r["peak"] == 64000 and r["worst"] > 1
                                for r in full if r["name"] == "n0"))
            groups, reduced, quality = regroup(out, only={"n0", "n2"})
            self.assertTrue(all(quality.values()))
            self.assertEqual(len(reduced), 12)
            self.assertEqual(len(groups), 48)
            self.assertTrue(all(r["pairs"] == 30 for r in groups))
            self.assertTrue(all(r["name"] != "n1" and r["peak"] == 4096 and r["worst"] == 1
                                for r in reduced))
            with self.assertRaises(AssertionError):
                regroup(out, only={"unknown"})
            lines = file.read_text().splitlines()
            file.write_text("\n".join(lines[:-1])+"\n")
            with self.assertRaises(ValueError):
                measure.cells(out)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
