"""Synthetic archives and fake commands only. No compiler, clock or CPU pinning."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compile_price as p


def machine():
    return {"os": "Linux", "python": "fake", "model name": "CPU", "flags": "example",
            "versions": {tool: "fake" for tool in ("gcc", "clang", "size")}}


def unit(kit, task, mode, i, text):
    return f"{task}-{mode}-{i}-{text}"


class Price(unittest.TestCase):
    def setUp(self):
        for stub in (patch.object(p.sp, "Popen", side_effect=AssertionError("unexpected tool")),
                     patch.object(p.os, "sched_setaffinity"), patch.object(p, "environment", machine),
                     patch.object(p, "perf_counter_ns", side_effect=(10, 52)),
                     patch.object(p.t, "unit", unit)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_schedule(self):
        self.assertNotEqual(*[list(p.schedule(seed)) for seed in p.SEEDS])
        for seed in p.SEEDS:
            plans = list(p.schedule(seed))
            self.assertEqual(len(plans), 384)
            for task, mode, phase in p.KEYS:
                if task == "R":
                    self.assertIn(mode, ("opt", "safe", "carry"))
                group = [r for r in plans if (r["task"], r["mode"], r["phase"]) == (task, mode, phase)]
                self.assertEqual([r["round"] for r in group], list(range(16)))
                self.assertEqual(sum(r["flip"] for r in group), 8)

    def test_compile(self):
        units = tuple(f"source{i}" for i in range(8))
        with TemporaryDirectory() as work:
            folder = Path(work)
            expected = iter(range(8))

            def compile_stub(cmd, *, cwd, check):
                i = next(expected)
                self.assertEqual(cmd, ["gcc", "-O3", "-march=native", "-std=c11",
                                       "-c", f"lib{i}.c", "-o", f"lib{i}.o"])
                self.assertEqual(folder, cwd)
                self.assertTrue(check)
                self.assertEqual((cwd/cmd[-3]).read_text(), units[i])
                self.assertFalse((cwd/cmd[-1]).exists())
                (cwd/cmd[-1]).write_bytes(bytes([i]))

            (folder/"lib0.o").write_bytes(b"old")
            with patch.object(p.sp, "run", compile_stub):
                ns, data = p.measure(folder, "E", "opt", "gcc", None, units)
            self.assertEqual(ns, 42)
            self.assertEqual(data, tuple(bytes([i]) for i in range(8)))

    def test_generation(self):
        units = ("code",)*8
        with patch.object(p, "generate", side_effect=[units, ("wrong",)*8, units, units]) as gen:
            with self.assertRaises(AssertionError):
                p.measure(None, "E", "opt", "generate", None, units)
            self.assertEqual(gen.call_count, 4)

    def collect(self, folder, seed):
        expected = list(p.KEYS)
        for plan in p.schedule(seed):
            for side in (plan["flip"], 1-plan["flip"]):
                expected.append((plan["task"], plan["mode"] if side else "opt", plan["phase"]))
        calls = iter(expected)

        def fake_measure(tmp, task, mode, phase, source, units):
            self.assertEqual(next(calls), (task, mode, phase))
            if phase == "generate":
                return 100, tuple(c.encode() for c in units)
            size = 111 if mode == "reload" else 110 if mode == "carry" else 100
            return size, (b"x"*size,)*8

        with patch.object(p, "measure", fake_measure), patch.object(p.t, "text_bytes", return_value=33):
            p.collect(folder, seed)
        self.assertIsNone(next(calls, None))

    def tamper(self, folder, name, mutate):
        path, meta = folder/name, folder/"env.json"
        info, data = meta.read_bytes(), path.read_bytes()
        rows = p.t.native.read(path)
        mutate(rows)
        path.unlink()
        p.t.native.write(path, rows)
        with self.assertRaises(AssertionError):
            p.replay(folder, p.SEEDS[0])
        env = json.loads(info)
        env["hashes"][name] = p.t.digest(path.read_bytes())
        meta.write_text(json.dumps(env))
        with self.assertRaises((AssertionError, ValueError)):
            p.replay(folder, p.SEEDS[0])
        meta.write_bytes(info)
        path.write_bytes(data)

    def test_archive(self):
        with TemporaryDirectory() as work, redirect_stdout(StringIO()) as out:
            root = Path(work)
            first = root/"cost1"
            self.collect(first, p.SEEDS[0])
            self.collect(root/"cost2", p.SEEDS[1])
            with self.assertRaises(FileExistsError):
                self.collect(first, p.SEEDS[0])
            with self.assertRaises(AssertionError):
                p.replay(first, p.SEEDS[1])
            runtime = SimpleNamespace(machine={cc: machine() for cc in p.t.CC},
                                      builds={(cc, t, m): {"lib_text": 264}
                                              for t, m, cc in p.KEYS if cc in p.t.CC})
            with patch.object(p.t, "replay", return_value=runtime) as replay:
                p.both(root, root)
                self.assertEqual(replay.call_count, 2)
            self.assertIn("cost E carry pass", out.getvalue())
            self.assertIn("cost E reload 1/gcc/time 1/gcc/size", out.getvalue())
            series = p.replay(first, p.SEEDS[0])
            runtime.builds["clang", "R", "carry"]["lib_text"] -= 1
            with self.assertRaises(AssertionError):
                p.check_timing(series, runtime)
            for control in (90, 110, 89, 111):
                series.pairs["E", "opt", "gcc"] = [(100, control)]*16
                flags = p.limits(series, "E", "reload", "gcc")[2]
                self.assertEqual(flags, ["time" if 90 <= control <= 110 else "noise", "size"])

            self.tamper(first, "timing.csv", lambda r: r.pop())
            self.tamper(first, "timing.csv", lambda r: r[0].update(ns_opt=0))
            self.tamper(first, "timing.csv", lambda r: r[0].update(flip=1-int(r[0]["flip"])))
            self.tamper(first, "builds.csv", lambda r: r[0].update(digest="ff"*32))
            self.tamper(first, "builds.csv", lambda r: r[8].update(source="ff"*32))
            self.tamper(first, "builds.csv", lambda r: r[8].update(text=100))


if __name__ == "__main__":
    unittest.main()
