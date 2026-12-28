"""Synthetic archives only. No native builds, CPU affinity changes or timing."""
from collections import Counter
from itertools import product
from pathlib import Path
from struct import unpack_from
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import open_languages as run
from open_languages import lang, native, primary, rt


def samples(seed):
    assert seed in run.SEEDS
    result = {}
    for task, order in product(rt.TASKS, (*run.ORDERS, "split")):
        raw = native.packet(task, list(native.records(task, [(1, -3, 10), (0, 5, 6)])), 128)
        row = dict(task=task, order=order, reps=128, n=2, inputs=native.digest(raw[56:]),
                   outputs=native.digest(raw[16:56]))
        result[task, order] = raw, row
    return result


class LanguagesOpen(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(native, "N", 2),
                  patch.object(primary.grid, "inputs", samples),
                  patch.object(rt.sp, "Popen", side_effect=AssertionError("execution"))):
            p.start()
            self.addCleanup(p.stop)

    def test_schedule(self):
        self.assertEqual(run.SEEDS, (201802, 201803))
        modes = ("cpp", "rust", "goose", "safe", "fast", "blood", "c", "record",
                 "window", "local", "defer")
        orders = ("random", "grouped", "early", "none", "dense")
        with run.experiment():
            for seed in run.SEEDS:
                got = Counter(tuple(r[k] for k in ("cc", "task", "order", "app", "ref", "flip"))
                              for r in rt.schedule(seed))
                keys = product(("gcc",), "ST", orders, modes, ("c", "record"), (0, 1))
                self.assertEqual(got, dict.fromkeys(keys, 16))
                self.assertEqual(sum(got.values()), 7040)
            self.assertEqual(native.DRIVER, native.ROOT/"driver.c")
            self.assertEqual(rt.metadata(seed)["driver"], native.digest(native.DRIVER.read_bytes()))
            self.assertEqual(rt.metadata(seed)["reps"], 32)
        with run.experiment(san=True):
            self.assertEqual(set(rt.MODES), {*primary.MODES, "cpp", "goose"})
            self.assertEqual(run.grid_time.MODES, rt.MODES)
        with primary.experiment():
            self.assertEqual(native.DRIVER, run.grid_time.DRIVER)
            self.assertIsNot(rt.metadata, run.metadata)

    def test_inputs(self):
        seed = run.SEEDS[0]
        original, current = samples(seed), run.inputs(seed)
        for key, (raw, desc) in current.items():
            self.assertEqual(raw[16:], original[key][0][16:])
            self.assertEqual(unpack_from("<QQ", raw), (2, 32))
            self.assertEqual(desc["reps"], 32)
        def rows(data):
            return [{k: str(v) for k, v in row.items()} for _, row in data.values()]
        a, b = rows(current), rows(original)
        run.verify_inputs(a, b)
        for field in ("inputs", "outputs"):
            with self.assertRaises(AssertionError):
                run.verify_inputs([*a[:-1], dict(a[-1], **{field: "bad"})], b)
        with self.assertRaises(AssertionError):
            run.verify_inputs(a[:-1], b)

    def test_replay(self):
        seed = run.SEEDS[0]
        with run.experiment(), TemporaryDirectory() as work:
            folder = Path(work)
            native.write(folder/"inputs.csv", [row for _, row in run.inputs(seed).values()])
            expected = run.expected(run.sources())
            builds = []
            for t, m in product(rt.TASKS, rt.MODES):
                builds.append(dict(expected[t, m], cc="gcc", object_hash="ab"*32, binary="cd"*32,
                                   text=2, object_text=1, size=6, object_size=3, emit_ns=int(m!="c"),
                                   build_ns=5, first_ns=7, object_ns=1, driver_ns=1, link_ns=1,
                                   object_cpu_ns=1, driver_cpu_ns=1, link_cpu_ns=1))
            native.write(folder/"builds.csv", builds)
            rows = [dict(r, ns_app=117, ns_ref=100, peak_app=21, peak_ref=25)
                    for r in rt.schedule(seed)]
            host = dict(os="Linux", python="test", flags="test", versions=dict.fromkeys(lang.TOOLS, "v"))
            host["model name"] = "CPU"
            def save():
                native.write(folder/"timing.csv", rows)
                hashes = {s: native.digest((folder/f"{s}.csv").read_bytes()) for s in rt.TABLES}
                rt.save(folder/"env.json", dict(**run.metadata(seed), machine=host, hashes=hashes))
            save()
            current = rt.replay(folder, seed)
            old_host = dict(host, versions=dict.fromkeys(("gcc", "clang", "size", "ld"), "v"))
            old = (old_host, {k: dict(v, binary="ef"*32) for k, v in current[1].items()
                              if k[2] in primary.MODES}, {})
            self.assertEqual(current[2]["gcc", "T", "dense", "blood", "record"], (1.17, 21, 25))
            run.verify_runs([current]*2, [old]*2)
            for field in ("source", "unit", "object_hash"):
                row = old[1]["gcc", "T", "defer"]
                with patch.dict(row, {field: "11"*32}), self.assertRaises(AssertionError):
                    run.verify_runs([current]*2, [old]*2)
            bad = dict(current[1])
            key = "gcc", "S", "goose"
            bad[key] = dict(bad[key], binary="00"*32)
            with self.assertRaises(AssertionError):
                run.verify_runs([current, (host, bad, {})], [old]*2)
            rows[-1]["flip"] ^= 1
            (folder/"timing.csv").unlink()
            (folder/"env.json").unlink()
            save()
            with self.assertRaises(AssertionError):
                rt.replay(folder, seed)

    def test_limits(self):
        base = {("gcc", "S", "early", a, b): (1., 32768, 32768) for a, b in run.PAIRS}
        other = dict(base)
        other["gcc", "S", "early", "defer", "c"] = (.75, 4, 32769)
        other["gcc", "S", "early", "defer", "record"] = (.750001, 4, 5)
        other["gcc", "S", "early", "rust", "record"] = (1.100001, 4, 5)
        other["gcc", "S", "early", "record", "record"] = (1.050001, 4, 5)
        self.assertEqual(run.gaps("early", other), (.75, .750001))
        _, peaks, noise, passed = run.gates("S", "early", [base, other])
        self.assertEqual(peaks["c"], 32769)
        self.assertEqual(noise, 1)
        self.assertEqual({m for m in passed if not passed[m]}, {"rust", "c"})


if __name__ == "__main__":
    unittest.main()
