"""Synthetic archives only. No compiler, kit, CPU pinning or executable required."""
from array import array
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import timing as t


def fake_environment(cc):
    return {"os": "Linux", "python": "fake", "model name": "CPU", "flags": "example",
            "versions": {tool: "fake" for tool in t.TOOLS[cc]}}


def fake_build(kit, folder, cc, task, mode, source, san):
    assert not san
    return dict(cc=cc, task=task, mode=mode, ns=123, child_ns=117, size=8192, text=3300,
                lib_text=1024 if mode not in t.EXTERNAL or mode == "cpp" else None,
                source=t.native.source_hash(source), binary="ab"*32)


class Timing(unittest.TestCase):
    def test_schedule(self):
        for seed in t.SEEDS:
            def sequence(cc):
                return [(p["round"], p["task"], p["mode"], p["order"], p["flip"])
                        for p in t.schedule(cc, seed)]
            gcc, clang = sequence("gcc"), sequence("clang")
            self.assertEqual(len(gcc), 1920)
            self.assertEqual(len(clang), 1152)
            self.assertEqual([x for x in gcc if x[2] not in t.EXTERNAL], clang)
        self.assertNotEqual(list(t.schedule("clang", t.SEEDS[0])), list(t.schedule("clang", t.SEEDS[1])))
        self.assertNotIn("peel", t.modes("gcc", "R"))
        self.assertNotIn("reload", t.modes("clang", "R"))
        self.assertEqual(t.EXTERNAL["zig_safe"], "safe")
        self.assertNotIn("safe", t.EXTERNAL)
        self.assertEqual(t.driver().replace("reps > 1024", "reps > 128"), t.native.DRIVER.read_text())

    def collect(self, folder, second, cc):
        expected = []
        for plan in t.schedule(cc, t.SEEDS[second]):
            task, mode = plan["task"], plan["mode"]
            ratio = 111 if mode == "safe" else 100
            if cc == "clang" and task == "E" and mode == "c":
                ratio = 106 if plan["order"] == "random" else 95
            pair = [(task+"_c", 100, 8), (task+"_"+mode, ratio, 12+plan["round"])]
            expected.extend(reversed(pair) if plan["flip"] else pair)
        calls = iter(expected)

        def fake_invoke(exe, raw, result, *, timed):
            reps = array("Q", raw[:32])[3]
            if timed:
                self.assertEqual(reps, 1024)
                name, ns, peak = next(calls)
                self.assertEqual(exe.parent.name, name)
                return ns, peak
            self.assertEqual(reps, 0)
            return 0, 0

        stamp = json.loads((t.BUNDLE/"sealed.json").read_text())["kit"]
        with patch.object(t, "checked_kit", return_value=stamp), \
                patch.object(t.os, "sched_setaffinity"), \
                patch.object(t, "environment", fake_environment), \
                patch.object(t, "build", fake_build), \
                patch.object(t.native, "invoke", fake_invoke):
            t.collect(None, folder, second, cc)
        self.assertIsNone(next(calls, None))

    def tamper(self, folder, name, mutate):
        path = folder / ("gcc-"+name)
        env = folder / "gcc-env.json"
        original, info = path.read_bytes(), env.read_bytes()
        rows = t.native.read(path)
        mutate(rows)
        path.unlink()
        t.native.write(path, rows)
        with self.assertRaises(AssertionError):
            t.replay(folder, False)
        metadata = json.loads(info)
        metadata["hashes"][name] = t.digest(path.read_bytes())
        env.write_text(json.dumps(metadata))
        with self.assertRaises((AssertionError, ValueError)):
            t.replay(folder, False)
        path.write_bytes(original)
        env.write_bytes(info)

    def test_archive(self):
        with TemporaryDirectory() as work, \
                patch.object(t.sp, "Popen", side_effect=AssertionError("unexpected execution")):
            apps = t.matrix("gcc")
            for task in t.TASKS:
                self.assertTrue(all("restrict" not in text for text in apps[task, "plain"]))
                self.assertTrue(all(f"apply{i}(" in code for i, code in enumerate(apps[task, "desc"])))
            folder = Path(work)/"first"
            for second, name in enumerate(("first", "repeat")):
                path = Path(work)/name
                for cc in t.CC:
                    self.collect(path, bool(second), cc)
                series = t.replay(path, bool(second))
                self.assertEqual(len(series.builds), 48)
                self.assertEqual(len(series.pairs), 96)
                self.assertEqual(series.noise, {("clang", "E", "random")})
                self.assertEqual(series.builds["gcc", "R", "plain"]["lib_text"], 1024)
                self.assertIsNone(series.builds["gcc", "E", "zig_safe"]["lib_text"])
                for key, pairs in series.pairs.items():
                    self.assertEqual(sum(p.flip for p in pairs), 16)
                    self.assertEqual(max(p.peak_app for p in pairs), 43)
                    if key[2] == "safe":
                        self.assertEqual({p.ratio for p in pairs}, {1.11})
            with self.assertRaises(FileExistsError):
                self.collect(folder, False, "gcc")
            with self.assertRaises(AssertionError):
                t.replay(folder, True)
            self.tamper(folder, "inputs.csv", lambda r: r[0].update(outputs="00"*32))
            self.tamper(folder, "builds.csv", lambda r: r[0].update(source="11"*32))
            self.tamper(folder, "builds.csv", lambda r: r[0].update(binary="xz"*32))
            self.tamper(folder, "timing.csv", lambda r: r.reverse())
            self.tamper(folder, "timing.csv", lambda r: r.pop())
            self.tamper(folder, "timing.csv", lambda r: r[0].update(flip=1-int(r[0]["flip"])))
            self.tamper(folder, "timing.csv", lambda r: r[0].update(peak_app=0))

    def test_sections_and_fallback(self):
        sections = ".text 20 0\n.text.unlikely 4 12\n.data 200 11\n.text 7 0\n"
        with patch.object(t.sp, "check_output", return_value=sections):
            self.assertEqual(t.text_bytes(Path("."), ["a.o", "b.o"]), 31)
        refusal = {"edge0": {"applied": False, "reason": "test"}}
        fake = SimpleNamespace(generate=lambda text, mode: ("C", refusal))
        with patch.dict(sys.modules, lower=fake):
            with self.assertRaises(AssertionError):
                t.unit(None, "E", "safe", 0, "source")

    def test_build_commands(self):
        source = list(t.foreign.units("E", "c"))
        with TemporaryDirectory() as work, patch.object(t.sp, "run") as run, \
                patch.object(t.sp, "Popen", side_effect=AssertionError("unexpected execution")), \
                patch.dict(t.os.environ, CLANG_SAN_RESOURCE="test-resources"), \
                patch.object(t.native, "cpu_time", side_effect=(5, 120)), \
                patch.object(t, "perf_counter_ns", side_effect=(10, 200)), \
                patch.object(t, "text_bytes", side_effect=(512, 768)):
            for san, cc in ((True, "clang"), (False, "gcc")):
                folder = Path(work)/cc

                def compile_stub(args, *, check, cwd):
                    self.assertTrue(check)
                    self.assertEqual(cwd, folder)
                    self.assertEqual(args[0], cc)
                    self.assertEqual("-fsanitize=address,undefined" in args, san)
                    self.assertEqual("-no-pie" in args, san and "-c" not in args)
                    self.assertEqual("test-resources" in args, san)
                    if "-c" not in args:
                        self.assertEqual(args.count("driver.o"), 1)
                        self.assertEqual(sum(name.endswith(".o") for name in args), 9)
                        (cwd/"app").write_bytes(b"x"*8192)

                run.side_effect = compile_stub
                run.reset_mock()
                row = t.build(None, folder, cc, "E", "c", source, san)
                self.assertEqual(run.call_count, 10)
                if san:
                    self.assertIsNone(row)
                else:
                    self.assertEqual((row["ns"], row["child_ns"]), (190, 115))
                    self.assertEqual((row["lib_text"], row["text"]), (512, 768))


if __name__ == "__main__":
    unittest.main()
