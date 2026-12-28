"""Synthetic archives only. No native processes, affinity changes or clock readings."""
from collections import Counter
from contextlib import ExitStack, nullcontext, redirect_stdout
from io import StringIO
from itertools import count, product
import json
from pathlib import Path
from struct import pack, unpack_from
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import timing
from timing import candidate, rt


class Timing(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(timing.experiment())
        stack.enter_context(patch.object(candidate, "ROOT", self.root))
        stack.enter_context(patch.object(rt.native, "N", 64))
        stack.enter_context(patch.object(rt.sp, "Popen", side_effect=AssertionError("execution")))
        stack.enter_context(patch.multiple(rt.os, sched_setaffinity=lambda *_: None,
                                           sched_getaffinity=lambda _: {0}))
        stack.enter_context(patch.dict(rt.os.environ, CLANG_SAN_RESOURCE="test-resources"))
        stack.enter_context(patch.object(rt, "environment", return_value={
            "os": "Linux", "python": "fake", "model name": "CPU", "flags": "test",
            "versions": dict.fromkeys(rt.TOOLS, "fake")}))
        stack.enter_context(patch.object(rt, "text_size", return_value=7))
        stack.enter_context(patch.object(rt, "perf_counter_ns", side_effect=count(1)))
        stack.enter_context(patch.object(rt.native, "cpu_time", side_effect=count(1)))
        stack.enter_context(patch.object(rt.sp, "run", self.run_command))
        stack.enter_context(redirect_stdout(StringIO()))
        self.san = False
        self.calls = Counter()

    def run_command(self, cmd, **kwargs):
        if len(cmd) > 1:
            self.assertEqual("-fsanitize=address,undefined" in cmd, self.san)
            self.assertEqual("-fno-sanitize-recover=all" in cmd, self.san)
            self.assertEqual("-no-pie" in cmd, self.san and cmd[-1] == "app")
            self.assertEqual("test-resources" in cmd, self.san and cmd[0] == "clang")
            (kwargs["cwd"]/cmd[-1]).write_bytes(b"synthetic object")
            return
        mode = cmd[0].parent.name.split("_")[-1]
        reps, = unpack_from("<Q", kwargs["input"], 8)
        self.calls[mode, reps] += 1
        record = {"c": (50, 5), "window": (100, 8), "mask": (40, 4)}[mode]
        out = pack("<QQ", *record) if reps else bytes(16)
        return rt.sp.CompletedProcess(cmd, 0, stdout=out, stderr=b"")

    def test_sanitize(self):
        self.san = True
        with patch.object(sys, "argv", ["timing.py", "--sanitize"]):
            rt.main()
        self.assertEqual(self.calls, {(mode, 0): 88 for mode in rt.MODES})
        rt.perf_counter_ns.assert_not_called()
        rt.native.cpu_time.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_canonical(self):
        apps = rt.sources()
        for task, source in candidate.compare.sources().items():
            for mode in ("window", "mask"):
                self.assertEqual(apps[task, mode], source)
        with patch.object(candidate, "compiler", return_value=nullcontext()):
            with self.assertRaises(AssertionError):
                rt.expected_builds(apps)

    def test_archives(self):
        self.assertEqual(rt.SEEDS, (201781, 201782))
        self.assertEqual(rt.MODES, ("c", "window", "mask"))
        pairs = (("window", "window"), ("mask", "window"), ("mask", "c"), ("c", "c"))
        for folder, seed in zip(("first", "repeat"), rt.SEEDS, strict=True):
            path = self.root/folder
            rt.collect(path, seed)
            rows = rt.native.read(path/"timing.csv")
            balances = Counter((r["cc"], r["task"], r["order"], (r["app"], r["ref"]),
                                int(r["flip"])) for r in rows)
            keys = product(rt.CC, "ST", rt.native.ORDERS, pairs, (0, 1))
            self.assertEqual(balances, dict.fromkeys(keys, 16))
            _, builds, cells = rt.replay(path, seed)
            self.assertEqual(len(builds), 12)
            self.assertEqual(cells["gcc", "S", "random", "mask", "window"], (.4, 4, 8))
            self.assertEqual(cells["clang", "T", "grouped", "mask", "c"], (.8, 4, 5))
            self.assertEqual(cells["clang", "S", "random", "window", "window"], (1, 8, 8))
            self.assertEqual(cells["gcc", "T", "grouped", "c", "c"], (1, 5, 5))
        with patch.object(sys, "argv", ["timing.py"]), patch.object(rt.sp, "run") as run:
            rt.main()
            run.assert_not_called()

    def test_tamper(self):
        folder, seed = self.root/"first", rt.SEEDS[0]
        rt.collect(folder, seed)
        builds, env = folder/"builds.csv", folder/"env.json"
        data, info = rt.native.read(builds), json.loads(env.read_text())
        for field in ("mode", "source", "trace", "emitted"):
            rows = [r.copy() for r in data]
            rows[1][field] = "mask" if field == "mode" else "ab"*32
            builds.unlink()
            rt.native.write(builds, rows)
            info["hashes"]["builds"] = rt.digest(builds.read_bytes())
            env.write_text(json.dumps(info))
            with self.assertRaises(AssertionError):
                rt.replay(folder, seed)


if __name__ == "__main__":
    unittest.main()
