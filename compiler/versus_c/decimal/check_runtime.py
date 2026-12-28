"""Small synthetic archives only. No compiler processes, affinity changes or real timers."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from itertools import count, product
import json
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import runtime as rt


class Runtime(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(rt.native, "N", 64))
        stack.enter_context(patch.object(rt.sp, "Popen", side_effect=AssertionError("execution")))
        stack.enter_context(patch.object(rt.os, "sched_setaffinity"))
        stack.enter_context(patch.object(rt.os, "sched_getaffinity", return_value={0}))
        stack.enter_context(patch.object(rt, "perf_counter_ns", count(1).__next__))
        stack.enter_context(patch.object(rt.native, "cpu_time", count(1).__next__))
        stack.enter_context(patch.object(rt, "text_size", return_value=7))
        stack.enter_context(patch.object(rt, "environment", return_value={
            "os": "Linux", "python": "fake", "model name": "CPU", "flags": "test",
            "versions": dict.fromkeys(rt.TOOLS, "fake")}))
        stack.enter_context(patch.dict(rt.os.environ, CLANG_SAN_RESOURCE="test-resources"))
        stack.enter_context(redirect_stdout(StringIO()))

    def test_schedule(self):
        cells = list(product(rt.CC, "ST", rt.native.ORDERS, rt.PAIRS, [0, 1]))
        self.assertEqual(len(cells), 64)
        for seed in rt.SEEDS:
            rows = list(rt.schedule(seed))
            self.assertEqual(len(rows), 1024)
            self.assertEqual([(r["round"], r["position"]) for r in rows],
                             list(product(range(32), repeat=2)))
            self.assertEqual(Counter((r["cc"], r["task"], r["order"], (r["app"], r["ref"]),
                                      r["flip"]) for r in rows), dict.fromkeys(cells, 16))
        self.assertNotEqual(*[list(rt.schedule(s)) for s in rt.SEEDS])

    def make(self, folder, seed, san=False):
        probes, builds = Counter(), Counter()
        calls = []
        if folder:
            for p in rt.schedule(seed):
                for role in (("app", "ref") if p["flip"] else ("ref", "app")):
                    calls.append(f'{p["cc"]}_{p["task"]}_{p[role]}')
        expected = iter(calls)
        packets = rt.native.inputs(seed)

        def fake_run(cmd, **kwargs):
            if len(cmd) == 1:
                exe, = cmd
                probes[exe.parent.name] += 1
                task = exe.parent.name.split("_")[1]
                raw = packets[task, "random"][0]
                self.assertEqual(kwargs["input"], raw[:8]+bytes(8)+raw[16:])
                return SimpleNamespace(stdout=bytes(16), stderr=b"")
            self.assertNotIn("timeout", kwargs)
            cc, args, dest = cmd[0], cmd[1:-2], cmd[-1]
            builds[cc, dest] += 1
            self.assertEqual(args[:3], ["-std=c11", "-O3", "-march=native"])
            self.assertEqual("-fsanitize=address,undefined" in args, san)
            self.assertEqual("-fno-sanitize-recover=all" in args, san)
            self.assertEqual("-no-pie" in args, san and dest == "app")
            self.assertEqual("test-resources" in args, san and cc == "clang")
            (kwargs["cwd"]/dest).write_bytes(b"synthetic object")

        def fake_invoke(exe, raw, *, timed):
            name = exe.parent.name
            self.assertEqual(unpack("<Q", raw[8:16])[0], 32 if timed else 0)
            if not timed:
                probes[name] += 1
                return 0, 0
            self.assertEqual(next(expected), name)
            mode = name.split("_")[-1]
            return {"c": (50, 5), "base": (100, 8), "value": (40, 4)}[mode]

        with patch.object(rt.sp, "run", fake_run), patch.object(rt.native, "invoke", fake_invoke):
            rt.collect(folder, seed, san=san)
        self.assertIsNone(next(expected, None))
        self.assertEqual(len(probes), 12)
        self.assertEqual(set(probes.values()), {11})
        self.assertEqual(builds, dict.fromkeys(product(rt.CC, ("work.o", "driver.o", "app")), 6))

    def test_sanitize(self):
        self.make(None, rt.SEEDS[0], True)
        rt.os.sched_setaffinity.assert_not_called()
        self.assertEqual(rt.os.environ["ASAN_OPTIONS"], "detect_leaks=0")

    def test_results(self):
        first, repeat = self.root/"first", self.root/"repeat"
        for folder, seed in zip((first, repeat), rt.SEEDS, strict=True):
            self.make(folder, seed)
            machine, builds, cells = rt.replay(folder, seed)
            self.assertEqual(len(cells), 32)
            self.assertEqual(len(builds), 12)
            self.assertEqual(cells["gcc", "S", "random", "value", "base"], (.4, 4, 8))
            self.assertEqual(cells["clang", "T", "grouped", "value", "c"], (.8, 4, 5))
            self.assertEqual(cells["clang", "S", "random", "base", "base"], (1, 8, 8))
            self.assertEqual(cells["gcc", "T", "grouped", "c", "c"], (1, 5, 5))
        rt.results(first, repeat)
        with self.assertRaises(FileExistsError):
            rt.collect(first, rt.SEEDS[0])
        with self.assertRaises(AssertionError):
            rt.replay(first, rt.SEEDS[1])

    def test_tamper(self):
        folder, seed = self.root/"first", rt.SEEDS[0]
        self.make(folder, seed)
        env = folder/"env.json"
        info = env.read_bytes()
        for table, field, value in (("inputs", "outputs", "ff"*32), ("builds", "emitted", "ab"*32),
                                    ("builds", "decision", "window"), ("builds", "first_ns", 1),
                                    ("timing", "peak_ref", 0), ("timing", None, None)):
            path = folder/f"{table}.csv"
            old, rows = path.read_bytes(), rt.native.read(path)
            if field:
                rows[0][field] = value
            else:
                rows[0], rows[1] = rows[1], rows[0]
            path.unlink()
            rt.native.write(path, rows)
            with self.assertRaises(AssertionError):
                rt.replay(folder, seed)
            meta = json.loads(info)
            meta["hashes"][table] = rt.digest(path.read_bytes())
            env.write_text(json.dumps(meta))
            with self.assertRaises(AssertionError):
                rt.replay(folder, seed)
            env.write_bytes(info)
            path.write_bytes(old)


if __name__ == "__main__":
    unittest.main()
