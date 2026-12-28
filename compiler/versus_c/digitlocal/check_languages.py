"""Synthetic archives only. No external tools, affinity changes or clock readings."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from itertools import count, product
import json
from pathlib import Path
from struct import pack, unpack_from
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import languages as lang
from languages import native, rt


class Languages(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(lang, "ROOT", self.root))
        stack.enter_context(lang.experiment())
        stack.enter_context(patch.object(native, "N", 64))
        stack.enter_context(patch.object(rt.sp, "Popen", side_effect=AssertionError("execution")))
        stack.enter_context(patch.multiple(rt.os, sched_setaffinity=lambda *_: None,
                                           sched_getaffinity=lambda _: {0}))
        stack.enter_context(patch.dict(rt.os.environ))
        stack.enter_context(patch.object(rt, "environment", return_value={
            "os": "Linux", "python": "fake", "model name": "CPU", "flags": "test",
            "versions": dict.fromkeys(lang.TOOLS, "fake")}))
        stack.enter_context(patch.object(rt, "text_size", return_value=2))
        stack.enter_context(patch.object(rt, "perf_counter_ns", side_effect=count(1)))
        stack.enter_context(patch.object(native, "cpu_time", side_effect=count(1)))
        stack.enter_context(patch.object(rt.sp, "run", self.run_command))
        stack.enter_context(redirect_stdout(StringIO()))
        self.san = False
        self.calls = Counter()

    def run_command(self, cmd, **kwargs):
        if len(cmd) == 1:
            mode = cmd[0].parent.name.split("_")[-1]
            reps, = unpack_from("<Q", kwargs["input"], 8)
            self.calls[mode, reps] += 1
            ns, peak = (100, 4) if mode == "c" else (115, 8)
            out = pack("<QQ", ns, peak) if reps else bytes(16)
            return rt.sp.CompletedProcess(cmd, 0, stdout=out, stderr=b"")
        folder = kwargs["cwd"]
        if cmd[0] in ("gcc", "g++"):
            self.assertEqual("-fsanitize=address,undefined" in cmd, self.san)
            self.assertEqual("-fno-sanitize-recover=all" in cmd, self.san)
            if cmd[-1] == "app":
                self.assertEqual("-no-pie" in cmd, self.san)
            if native.DRIVER in cmd and folder.name.endswith(("goose", "blood")):
                self.assertIn("-D"+folder.name.split("_")[-1].upper(), cmd)
        if cmd[0] == "git":
            (folder/"radix").mkdir()
        elif cmd[0] == "blood":
            (folder/"work.a").write_bytes(b"archive")
            (folder/"out.h").touch()
        elif cmd[0] == "zig":
            (folder/"work.o").write_bytes(b"object")
        else:
            (folder/cmd[cmd.index("-o")+1]).write_bytes(b"synthetic")

    def test_probes(self):
        for self.san in (False, True):
            self.calls.clear()
            option = "--sanitize" if self.san else "--verify"
            with patch.object(sys, "argv", ["languages.py", option]):
                rt.main()
            modes = ("c", "cpp", "goose", *lang.local_scan.MODES) if self.san else lang.MODES
            self.assertEqual(self.calls, {(mode, 0): 44 for mode in modes})
            rt.perf_counter_ns.assert_not_called()
            native.cpu_time.assert_not_called()
            self.assertFalse(list(self.root.iterdir()))

    def test_pairs(self):
        self.assertEqual(lang.SEEDS, (201791, 201792))
        modes = ("c", "cpp", "rust", "goose", "safe", "fast", "blood",
                 "window", "mask", "local", "branch")
        for folder, seed in zip(native.SERIES, lang.SEEDS, strict=True):
            path = self.root/folder
            rt.collect(path, seed)
            rows = native.read(path/"timing.csv")
            counts = Counter((r["task"], r["order"], r["app"], r["ref"], int(r["flip"]))
                             for r in rows)
            keys = product("ST", native.ORDERS, modes, ("c",), (0, 1))
            self.assertEqual(counts, dict.fromkeys(keys, 16))
            _, builds, cells = rt.replay(path, seed)
            self.assertEqual(len(builds), 22)
            self.assertEqual(cells["gcc", "T", "grouped", "c", "c"], (1, 4, 4))
            self.assertEqual(cells["gcc", "S", "random", "blood", "c"], (1.15, 8, 4))
        self.assertEqual(self.calls["c", 32], 12*2*2*2*32)
        for mode in modes[1:]:
            self.assertEqual(self.calls[mode, 32], 2*2*2*32)
        with patch.object(sys, "argv", ["languages.py"]), patch.object(rt.sp, "run") as run:
            rt.main()
            run.assert_not_called()

    def test_programs(self):
        apps = lang.sources()
        for (task, mode), source in apps.items():
            if mode in lang.local_scan.MODES:
                self.assertEqual(source, native.canonical(task))
            else:
                self.assertEqual(source, native.foreign.source(task, mode))
        compiler = lang.local_scan.compiler
        with patch.object(lang.local_scan, "compiler", lambda _: compiler("window")):
            with self.assertRaises(AssertionError):
                lang.expected(apps)

    def test_damage(self):
        path, seed = self.root/"first", lang.SEEDS[0]
        rt.collect(path, seed)
        manifest = path/"env.json"
        original = manifest.read_bytes()
        for table, field, value, refresh in (
            ("timing", "ns_app", "101", False),
            ("timing", "ref", "cpp", True),
            ("timing", "peak_ref", "0", True),
            ("inputs", "l1", "9999999", True),
            ("builds", "source", "ff"*32, True),
            ("builds", "unit", "00"*32, True),
        ):
            with self.subTest(field=field):
                name = path/(table+".csv")
                prior = name.read_bytes()
                rows = native.read(name)
                rows[-1][field] = value
                name.unlink()
                native.write(name, rows)
                if refresh:
                    info = json.loads(original)
                    info["hashes"][table] = native.digest(name.read_bytes())
                    manifest.write_text(json.dumps(info))
                with self.assertRaises(AssertionError):
                    rt.replay(path, seed)
                name.write_bytes(prior)
                manifest.write_bytes(original)
        meta = json.loads(original)
        meta["foreign"]["adapters"]["T"]["blood"] = ""
        manifest.write_text(json.dumps(meta))
        with self.assertRaises(AssertionError):
            rt.replay(path, seed)


if __name__ == "__main__":
    unittest.main()
