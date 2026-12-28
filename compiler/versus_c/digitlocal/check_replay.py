"""Small synthetic archives. No native processes or real timer calls."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from fractions import Fraction
from io import StringIO
from itertools import product
import json
from pathlib import Path
from struct import unpack_from
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import replay
from replay import native, rt


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(rt.sp, "Popen", side_effect=AssertionError("execution")):
            cls.rows = replay.ledger()

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(replay.experiment())
        stack.enter_context(patch.object(rt.sp, "Popen", side_effect=AssertionError("execution")))
        stack.enter_context(patch.object(rt, "perf_counter_ns", side_effect=AssertionError("clock")))
        stack.enter_context(redirect_stdout(StringIO()))

    def test_roster(self):
        self.assertEqual(len(self.rows), 24)
        self.assertEqual(len({r["source_final"] for r in self.rows}), 12)
        for key in ("positions", "program", "source_final", "preparation", "charged", "pair"):
            rows = [r.copy() for r in self.rows]
            rows[0][key] = -1
            with self.assertRaises(AssertionError):
                replay.validate(rows)
        apps = rt.sources()
        src = apps["T", "window5"]
        a, b = [rt.generate(src, label)[0] for label in ("window5", "local5")]
        replay.check_scan(a, b, mode="local")
        with self.assertRaises(AssertionError):
            replay.check_scan(a, b + "\n", mode="local")

    def test_prices(self):
        keys = product(rt.CC, rt.TASKS, native.ORDERS, replay.PAIRS)
        first = {(c, t, o, a, b): (1.0, 5, 6) for c, t, o, (a, b) in keys}
        second = first.copy()
        second["gcc", "S", "grouped", "local0", "c"] = (1.10, 32768, 32769)
        second["gcc", "S", "grouped", "local1", "c"] = (1.10001, 4, 5)
        first["gcc", "T", "random", "local2", "window2"] = (2.1, 32769, 3)
        first["gcc", "T", "grouped", "local3", "window3"] = (.8, 2, 32769)
        first["gcc", "S", "random", "c", "c"] = (.94999, 2, 3)
        with redirect_stdout(StringIO()) as out:
            runtime = replay.profile([first, second], "gcc")
        self.assertIn("noise gcc 1 of 8", out.getvalue())
        self.assertEqual(runtime["local", "S", 0], (1.10, 32768))
        self.assertEqual(runtime["window", "T", 3], (1., 32769))
        wins = replay.prices(self.rows, "gcc", runtime)
        self.assertEqual([wins["local", v] for v in (1.05, 1.10, 1.25)], [9, 10, 11])
        self.assertEqual(wins["window", 1.10], 11)
        for flag, total in enumerate((15085, 15342)):
            price = replay.score.cost.arm(self.rows, flag, "local", 1.10, runtime)
            self.assertEqual(price["price"], Fraction(total, 10))
        with redirect_stdout(StringIO()) as out:
            replay.prices(self.rows, "gcc", dict.fromkeys(runtime, (1.251, 1)))
        self.assertEqual(out.getvalue().count("tokens n/a"), 12)

    def test_archives(self):
        self.assertEqual(rt.SEEDS, (201795, 201796))
        self.assertEqual((native.N, native.REPS), (131072, 128))
        self.assertEqual(native.DRIVER, replay.DRIVER)
        self.assertEqual(rt.FLAGS, ["-std=c11", "-O3", "-march=native"])
        self.assertEqual(len(rt.PAIRS), 19)
        manifest = rt.expected_builds(rt.sources())

        def fake_build(folder, cc, task, mode, src, probes, *, san, timed):
            self.assertTrue(timed and not san)
            self.assertEqual(len(probes), 11)
            self.assertTrue(all(p[8:16] == bytes(8) for p in probes))
            row = manifest[task, mode]
            self.assertEqual(row["source"], replay.digest(src))
            return dict(row, cc=cc, binary="ab"*32, object_hash="bc"*32,
                        object_size=10, size=21, object_text=5, text=12,
                        emit_ns=int(mode != "c"), build_ns=5, first_ns=6,
                        **{p+s: 1 for p in rt.PHASES for s in ("_ns", "_cpu_ns")})

        def fake_invoke(exe, raw, *, timed):
            self.assertTrue(timed)
            self.assertEqual(unpack_from("<QQq", raw), (64, 128, 32))
            label = exe.parent.name.split("_")[-1]
            return (120 if label.startswith("window") else 100), 31

        machine = {"os": "Linux", "python": "fake", "model name": "CPU", "flags": "test",
                   "versions": dict.fromkeys(rt.TOOLS, "fake")}
        with patch.multiple(rt.os, sched_setaffinity=lambda *_: None, sched_getaffinity=lambda _: {0}), \
             patch.multiple(native, N=64, invoke=fake_invoke), \
             patch.multiple(rt, build=fake_build, environment=lambda: machine):
            for name, seed in zip(("first", "repeat"), rt.SEEDS, strict=True):
                path = self.root/name
                rt.collect(path, seed)
                data = native.read(path/"timing.csv")
                self.assertEqual(len(data), 4864)
                keys = product(rt.CC, "ST", native.ORDERS, rt.PAIRS, (0, 1))
                got = Counter((r["cc"], r["task"], r["order"], (r["app"], r["ref"]),
                               int(r["flip"])) for r in data)
                self.assertEqual(got, dict.fromkeys(keys, 16))
            self.assertTrue(replay.report(self.rows, self.root))
            with self.assertRaises(AssertionError):
                rt.replay(path, rt.SEEDS[0])
            self.tamper(path, seed, "builds", "trace", "00"*32)
            self.tamper(path, seed, "timing", "peak_ref", "0")
            self.tamper(path, seed, "timing", "flip", "2")
            self.tamper(path, seed, "inputs", "count", "0")

    def tamper(self, folder, seed, table, column, value):
        file, env = folder/f"{table}.csv", folder/"env.json"
        original, original_info = file.read_bytes(), env.read_bytes()
        rows = native.read(file)
        rows[1][column] = value
        edited = folder/"edited.csv"
        native.write(edited, rows)
        edited.replace(file)
        info = json.loads(original_info)
        info["hashes"][table] = replay.digest(file.read_bytes())
        env.write_text(json.dumps(info))
        with self.assertRaises(AssertionError):
            rt.replay(folder, seed)
        file.write_bytes(original)
        env.write_bytes(original_info)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    unittest.main()
