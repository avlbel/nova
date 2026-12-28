"""No clocks, builds, or stored timing series are required."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from struct import unpack_from
import unittest
from unittest.mock import patch

import transfer as trial
from transfer import replay, native, rt


class Transfer(unittest.TestCase):
    def setUp(self):
        for obj, name in ((rt.sp, "Popen"), (rt, "perf_counter_ns"), (native, "cpu_time")):
            guard = patch.object(obj, name, side_effect=AssertionError(name))
            guard.start()
            self.addCleanup(guard.stop)

    def test_schedule_and_inputs(self):
        with trial.experiment():
            self.assertEqual(rt.SEEDS, (201799, 201800))
            self.assertEqual((native.N, native.REPS), (65537, 128))
            self.assertEqual(native.DRIVER, replay.DRIVER)
            refs = ("c", "record")
            pairs = {("c", "c"), ("record", "c"), ("record", "record")}
            pairs.update((f"local{i}", ref) for i in range(6) for ref in refs)
            for seed in rt.SEEDS:
                got = Counter(tuple(row[k] for k in ("cc", "task", "order", "app", "ref", "flip"))
                              for row in rt.schedule(seed))
                self.assertEqual(sum(got.values()), 3840)
                self.assertEqual(got, {(c, t, k, a, b, f): 16 for c, t, k, (a, b), f in
                                      product(rt.CC, "ST", native.ORDERS, pairs, (0, 1))})
                samples = native.inputs(seed)
                for task in rt.TASKS:
                    for order in native.ORDERS:
                        raw = samples[task, order][0]
                        self.assertEqual(unpack_from("<QQq", raw), (65537, 128, 32768))
                    probes = list(native.checks(task, samples))
                    self.assertEqual(len(probes), 11)
                    self.assertTrue(all(p[8:16] == bytes(8) for p in probes))
        self.assertEqual((native.N, native.REPS), (131072, 32))

    def test_units(self):
        with trial.experiment():
            apps = rt.sources()
            expected = rt.expected_builds(apps)
            self.assertEqual(len(expected), 16)

            def emitted(folder, cc, task, mode, src):
                code, decision = rt.generate(src, mode)
                unit = code if mode == "c" else code + native.bridge(task)
                row = rt.identity(task, mode, src, code, decision)
                self.assertEqual(row["unit"], replay.digest(unit))
                return row

            with patch.object(trial.miss, "build", emitted):
                for key, text in apps.items():
                    self.assertEqual(rt.build(None, "gcc", *key, text), expected[key])
            apps["T", "local5"] = apps["T", "local0"]
            with self.assertRaises(AssertionError):
                rt.expected_builds(apps)

    def test_objects_and_machine(self):
        def fake(modes):
            return {"cpu": 1}, {key: dict.fromkeys(trial.FIELDS, key)
                                for key in product(rt.CC, rt.TASKS, modes)}, {}

        run = fake(trial.MODES)
        archived = fake(replay.LABELS)
        controls = fake(trial.miss.MODES)
        with redirect_stdout(StringIO()):
            trial.audit(run, archived, controls)
        for ref, mode in ((archived, "local5"), (archived, "c"), (controls, "record"), (controls, "c")):
            with patch.dict(ref[1]["clang", "T", mode], object_hash="changed"):
                with self.assertRaises(AssertionError):
                    trial.audit(run, archived, controls)
            with patch.dict(ref[0], cpu=2):
                with self.assertRaises(AssertionError):
                    trial.audit(run, archived, controls)
        repeat = fake(trial.MODES)
        with trial.experiment():
            for data, change in ((repeat[0], {"cpu": 2}),
                                 (repeat[1]["gcc", "S", "local0"], {"binary": "changed"})):
                with patch.dict(data, change), patch.object(rt, "replay", side_effect=[run, repeat]):
                    with self.assertRaises(AssertionError):
                        trial.series(trial.ROOT)

    def test_denominators(self):
        first = {(cc, task, order, *pair): (1., 11, 12) for cc, task, order, pair in
                 product(rt.CC, rt.TASKS, native.ORDERS, trial.PAIRS)}
        second = first.copy()
        rows = [{k: int(r[k]) if k != "task" else r[k]
                 for k in ("task", "program", "positions", "first", "final", "preparation",
                           "total", "charged")} for r in native.read(replay.score.SCORES)]
        first["gcc", "T", "random", "local0", "c"] = (1.10, 32768, 32769)
        second["gcc", "S", "random", "record", "record"] = (1.05, 17, 18)
        with redirect_stdout(StringIO()) as out:
            self.assertTrue(trial.report(rows, (first, second)))
        self.assertNotIn("noise", out.getvalue())
        second["gcc", "T", "grouped", "local1", "record"] = (1.1000001, 23, 24)
        first["gcc", "S", "random", "local2", "c"] = (1.11, 33, 39)
        first["gcc", "T", "grouped", "local3", "record"] = (.92, 32769, 25)
        first["gcc", "T", "random", "c", "c"] = (.94, 13, 14)
        with redirect_stdout(StringIO()) as out:
            self.assertFalse(trial.report(rows, (first, second)))
        text = out.getvalue()
        self.assertEqual(text.count("noise"), 1)
        self.assertIn("KiB c record 32769 25", text)
        for ref in ("c", "record"):
            self.assertIn(f"price gcc {ref} 1.10 positions 0 charged 15085 wins 10 of 12", text)
        self.assertIn("price gcc both 1.10 positions 1 charged 15342 wins 9 of 12", text)
        self.assertIn("price gcc both 1.05 positions 1 charged 15342 wins 8 of 12", text)
        self.assertIn("price gcc both 1.25 positions 0 charged 15085 wins 11 of 12", text)
        for t, order, app in product(rt.TASKS, native.ORDERS, trial.LOCALS):
            second["clang", t, order, app, "record"] = (1.26, 18, 19)
        with redirect_stdout(StringIO()) as out:
            trial.report(rows, (first, second))
        self.assertEqual(out.getvalue().count("tokens n/a"), 12)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    unittest.main()
