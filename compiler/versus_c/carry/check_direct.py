"""Exercise both series and the sanitizer path without a toolchain or CPU pinning."""
from array import array
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import direct as d


def environment(cc):
    return {"os": "Linux", "python": "3.10", "model name": "CPU", "flags": "example",
            "versions": {cc: "test compiler", "size": "test size"}}


class Direct(unittest.TestCase):
    def test_schedule(self):
        comparisons = {(a, b) for a in ("c", "c_prev", "c_mask", "c_state")
                       for b in (a, "c", "opt", "safe", "reload")}
        self.assertEqual(len(d.COMPARISONS), 19)
        self.assertEqual(set(d.COMPARISONS), comparisons)
        self.assertEqual(d.SEEDS, (201761, 201762))
        self.assertEqual(d.ORDERS, ("random", "grouped"))
        self.assertEqual(d.t.driver().replace("reps > 1024", "reps > 128"), d.native.DRIVER.read_text())
        for seed in d.SEEDS:
            gcc, clang = [list(d.schedule(cc, seed)) for cc in d.CC]
            self.assertEqual(len(gcc), 1824)
            self.assertEqual([dict(p, cc="clang") for p in gcc], clang)
            for i in range(48):
                rows = gcc[i*38:(i+1)*38]
                self.assertEqual([(r["round"], r["position"]) for r in rows], [(i, j) for j in range(38)])
                self.assertEqual({(r["base"], r["mode"], r["order"]) for r in rows},
                                 {(a, b, o) for a, b in comparisons for o in d.ORDERS})
        self.assertNotEqual(gcc, list(d.schedule("gcc", d.SEEDS[0])))

    def simulate(self, folder, second, cc):
        san = folder is None
        seed = d.SEEDS[second]
        samples = d.inputs(seed)
        calls = []
        if not san:
            for plan in d.schedule(cc, seed):
                a, b, order = plan["base"], plan["mode"], plan["order"]
                elapsed = 111 if b == "reload" else 100
                if cc == "clang" and a == b == "c_prev":
                    elapsed = 106 if order == "random" else 95
                pair = [(a, order, 100, 8), (b, order, elapsed, 12+plan["round"])]
                calls.extend(reversed(pair) if plan["flip"] else pair)
        expected = iter(calls)
        probes = []

        def invoke(exe, raw, result, *, timed):
            reps = array("Q", raw[:32])[3]
            if timed:
                self.assertFalse(san)
                self.assertEqual(reps, 1024)
                name, order, ns, peak = next(expected)
                self.assertEqual(exe.parent.name, name)
                self.assertEqual((raw, result), samples["E", order][:2])
                return ns, peak
            probes.append(exe.parent.name)
            self.assertEqual(reps, 0)
            return 0, 0

        def compile_c(cmd, *, cwd, check):
            self.assertTrue(check)
            self.assertEqual(cmd[:3], [cc, "-O3", "-march=native"])
            self.assertIn("-std=c11", cmd)
            self.assertEqual("-fsanitize=address,undefined" in cmd, san)
            self.assertEqual("-fno-sanitize-recover=all" in cmd, san)
            self.assertEqual("-no-pie" in cmd, san and "-c" not in cmd)
            if "-c" in cmd:
                name = cmd[cmd.index("-c")+1]
                self.assertEqual(name, Path(name).name)
                self.assertTrue((cwd/name).is_file())
            else:
                self.assertEqual([v for v in cmd if v.endswith(".o")],
                                 ["driver.o"] + [f"lib{i}.o" for i in range(8)])
                (cwd/"app").write_bytes(b"x"*8192)

        with patch.object(d, "environment", environment), \
                patch.object(d.os, "sched_setaffinity") as affinity, \
                patch.object(d.native, "invoke", invoke), \
                patch.object(d.t.sp, "run", side_effect=compile_c) as compile_calls, \
                patch.object(d.t, "text_bytes", return_value=2048), \
                patch.object(d.t, "perf_counter_ns", side_effect=[10, 200]*7) as clock, \
                patch.object(d.native, "cpu_time", side_effect=[3, 122]*7), \
                patch.dict(d.os.environ):
            d.collect(folder, second, cc, san)
            self.assertEqual(compile_calls.call_count, 70)
            self.assertEqual(clock.call_count, 0 if san else 14)
            if san:
                affinity.assert_not_called()
            else:
                affinity.assert_called_once_with(0, {0})
        self.assertIsNone(next(expected, None))
        self.assertEqual(len(probes), 7*74)
        for mode in (*d.BASES, *d.NOVA):
            self.assertEqual(probes.count(mode), 74)

    def tamper(self, folder, name, mutate):
        path = folder / ("gcc-"+name)
        env = folder / "gcc-env.json"
        original, info = path.read_bytes(), env.read_bytes()
        rows = d.native.read(path)
        mutate(rows)
        path.unlink()
        d.native.write(path, rows)
        with self.assertRaises(AssertionError):
            d.replay(folder, False)
        metadata = json.loads(info)
        metadata["hashes"][name] = d.digest(path.read_bytes())
        env.write_text(json.dumps(metadata))
        with self.assertRaises((AssertionError, ValueError)):
            d.replay(folder, False)
        path.write_bytes(original)
        env.write_bytes(info)

    def test_archive(self):
        with TemporaryDirectory() as work, \
                patch.object(d.t.sp, "Popen", side_effect=AssertionError("unexpected execution")):
            first, repeat = Path(work)/"first", Path(work)/"repeat"
            for second, path in enumerate((first, repeat)):
                for cc in d.CC:
                    self.simulate(path, bool(second), cc)
                series = d.replay(path, bool(second))
                self.assertEqual(len(series.builds), 14)
                self.assertEqual(len(series.pairs), 76)
                self.assertEqual(series.noise, {("clang", "c_prev", "random")})
                for (cc, mode), row in series.builds.items():
                    self.assertEqual((row["ns"], row["child_ns"]), (190, 119))
                    if mode in d.BASES:
                        self.assertEqual(row["source"], d.native.source_hash(d.manual.units(mode)))
                        self.assertEqual(row["source"], row["emitted"])
                for key, pairs in series.pairs.items():
                    self.assertEqual(len(pairs), 48)
                    self.assertEqual(sum(p.flip for p in pairs), 24)
                    self.assertEqual(max(p.peak_app for p in pairs), 59)
                    if key[2] == "reload":
                        self.assertEqual({p.ratio for p in pairs}, {1.11})
            d.both(first, repeat)
            with self.assertRaises(FileExistsError):
                self.simulate(first, False, "gcc")
            with self.assertRaises(AssertionError):
                d.replay(first, True)
            self.tamper(first, "inputs.csv", lambda r: r[0].update(outputs="00"*32))
            self.tamper(first, "builds.csv", lambda r: r[0].update(source="11"*32))
            self.tamper(first, "builds.csv", lambda r: r[-1].update(emitted="22"*32))
            self.tamper(first, "builds.csv", lambda r: r[0].update(binary="xz"*32))
            self.tamper(first, "timing.csv", lambda r: r.reverse())
            self.tamper(first, "timing.csv", lambda r: r.pop())
            self.tamper(first, "timing.csv", lambda r: r[0].update(base="wrong"))
            self.tamper(first, "timing.csv", lambda r: r[0].update(flip=1-int(r[0]["flip"])))
            self.tamper(first, "timing.csv", lambda r: r[0].update(peak_app=0))
            env = repeat / "clang-env.json"
            info = json.loads(env.read_text())
            info["machine"]["versions"]["clang"] = "different"
            env.write_text(json.dumps(info))
            with self.assertRaises(AssertionError):
                d.both(first, repeat)

    def test_sanitized(self):
        with patch.object(d.t.sp, "Popen", side_effect=AssertionError("unexpected execution")):
            self.simulate(None, False, "clang")


if __name__ == "__main__":
    unittest.main()
