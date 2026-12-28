"""Small synthetic archives only. No external tools, no writes into historical data."""
from contextlib import ExitStack
import json
from pathlib import Path
from struct import iter_unpack, unpack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cases import TASKS, canonical, digest
import native


class NativeReplay(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        self.programs = self.root/"programs.json"
        stack.enter_context(patch.object(native, "ROOT", self.root))
        stack.enter_context(patch.object(native, "N", 64))
        stack.enter_context(patch.object(native.os, "sched_setaffinity"))
        stack.enter_context(patch.object(native, "environment", return_value={"versions": {}}))
        stack.enter_context(patch.object(native.sp, "run", side_effect=AssertionError("execution")))

    def test_packets(self):
        samples = native.inputs(native.PILOT)
        for task in TASKS:
            hits = {}
            totals = {}
            for order in native.ORDERS:
                raw, row = samples[task, order]
                self.assertEqual(unpack("<QQq", raw[:24]), (64, 32, 32))
                self.assertEqual(row["inputs"], digest(raw[56:]))
                words = list(iter_unpack("<ii" if task == "S" else "<iiii", raw[56:]))
                hits[order] = [(a[0] != b[0] if task == "S" else a[1] < b[0])
                               for a, b in zip(words, words[1:])]
                totals[order] = [a[-1] for a, hit in zip(words, hits[order]) if hit]
            self.assertEqual(hits["grouped"], [False]*31 + [True]*32)
            self.assertNotEqual(hits["random"], hits["grouped"])
            self.assertEqual(totals["random"], totals["grouped"])
            probes = list(native.checks(task, samples))
            self.assertEqual(len(probes), 11)
            self.assertTrue(all(raw[8:16] == bytes(8) for raw in probes))
            self.assertEqual(unpack("<qqqqq", probes[6][16:56]),
                             (4097, 0, 7, 0, -7 if task == "T" else 0))
            self.assertEqual(unpack("<q", probes[7][16:24]), (2,))

    def make(self, folder, seed):
        def fake_build(path, key, source, san):
            decision = "same radix" if key[2] else "applied"
            return dict(name=native.name(key), mode=key[0], task=key[1], idx=key[2],
                        digits=decision if key[0] == "digits" else "", ns=1, child_ns=1,
                        size=1, source=digest(source), binary="05"*32)

        def fake_run(exe, raw, *, timed):
            self.assertEqual(unpack("<Q", raw[8:16])[0], native.REPS if timed else 0)
            if not timed:
                return 0, 0
            if exe.parent.name.startswith("digits_"):
                return (121, 13) if seed == native.SEEDS[1] else (103, 27)
            return 100, 8

        with patch.object(native, "build", fake_build), patch.object(native, "invoke", fake_run):
            native.collect(folder, seed, False, self.programs)

    def test_pilot_without_programs(self):
        folder = self.root/"pilot"
        self.make(folder, native.PILOT)
        stats = native.replay(folder, native.PILOT, self.programs)
        self.assertEqual(len(stats), 12)
        self.assertEqual(stats["digits", "S", 0, "grouped"], (1.03, 27))
        self.assertEqual(len(native.read(folder/"timing.csv")), 120)

    def test_program_and_schedule(self):
        data = {t: [canonical(t)] for t in TASKS}
        data["T"].append(canonical("T").replace("262144", "(131072 + 131072)", 1))
        body = json.dumps(data)
        self.programs.write_text(body)
        for folder, seed in zip(native.SERIES, native.SEEDS, strict=True):
            self.make(self.root/folder, seed)
        stats = native.results(self.programs)
        self.assertEqual(stats["digits", "T", 1], (1.21, 27))
        self.assertEqual(stats["opt", "S", 0], (1, 8))
        self.assertEqual(stats["c", "T", 0], (1, 8))
        folder = self.root / native.SERIES[0]
        args = folder, native.SEEDS[0], self.programs
        self.programs.write_text(body+"\n")
        with self.assertRaises(AssertionError):
            native.replay(*args)
        self.programs.write_text(body)
        lines = (folder/"timing.csv").read_bytes().splitlines(keepends=True)
        lines[1], lines[2] = lines[2], lines[1]
        (folder/"timing.csv").write_bytes(b"".join(lines))
        with self.assertRaises(AssertionError):
            native.replay(*args)
        env = json.loads((folder/"env.json").read_text())
        env["timing"] = digest(b"".join(lines))
        (folder/"env.json").write_text(json.dumps(env))
        with self.assertRaises(AssertionError):
            native.replay(*args)


if __name__ == "__main__":
    unittest.main()
