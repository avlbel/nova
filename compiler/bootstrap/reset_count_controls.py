"""Synthetic archives only. No compiler, kit installation, affinity change or app run."""
from array import array
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import reset_count_time as r

OLD = "if(t7){\n...\n}else{\n...\n}\n"
NEW = """v12=nv_unsigned(t7?v12:0,'+',t7,"6:9");\n"""


def mock_kit(root, name):
    path = root/name
    path.mkdir()
    for exe in ("check", "emit"):
        (path/exe).write_text(name+exe)
        (path/exe).chmod(0o700)
    (path/"c11.sh").write_bytes((r.BOOT/"c11.sh").read_bytes())
    (path/"prefix.h").write_bytes(r.prefix())
    seal(path)
    return path


def seal(path):
    data = "".join(f"{r.digest((path/k).read_bytes())}  {k}\n" for k in r.FILES)
    (path/"SHA256SUMS").write_text(data)


def mock_generate(kit, mode, text):
    assert mode == "b4"
    out = OLD if kit.name == "counter" or text.startswith("fn edge") else NEW
    return r.prefix().decode() + "/*" + text + "*/\n" + out


def mock_build(kit, folder, cc, task, mode, source, san):
    assert task == "R"
    folder.mkdir()
    if mode == "b4":
        for i, text in enumerate(source):
            lib = r.t.unit(kit, task, mode, i, text)
            (folder/f"lib{i}.c").write_text(lib)
    if san:
        assert mode in ("c", "b4", "goose", "cpp")
        return
    return dict(cc=cc, task=task, mode=mode, ns=123, child_ns=117, size=8192, text=3300,
                lib_text=1024 if mode not in r.t.EXTERNAL or mode == "cpp" else None,
                source=r.native.source_hash(source), binary="ab"*32)


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kits = {k: mock_kit(self.root, k) for k in r.KITS}
        for guard in (patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected execution")),
                      patch.object(r.os, "sched_setaffinity"),
                      patch.object(r.t.judge, "generate", mock_generate),
                      patch.object(r.t, "build", mock_build)):
            guard.start()
            self.addCleanup(guard.stop)

    def test_schedule(self):
        self.assertEqual(r.SEEDS, (201741, 201742))
        for seed in r.SEEDS:
            gcc, clang = (list(r.schedule(cc, seed)) for cc in r.CC)
            self.assertEqual((len(gcc), len(clang)), (1056, 480))
            keys = {("counter", "counter"), ("counter", "reset"),
                    ("c", "c"), ("c", "counter"), ("c", "reset")}
            def events(rows):
                return [(p["round"], p["base"], p["mode"], p["order"], p["flip"])
                        for p in rows if (p["base"], p["mode"]) in keys]
            self.assertEqual(events(gcc), events(clang))
            self.assertEqual({(p["base"], p["mode"]) for p in clang}, keys)
            for rows, count in ((gcc, 22), (clang, 10)):
                for j in range(48):
                    group = rows[j*count:(j+1)*count]
                    self.assertEqual([p["position"] for p in group], list(range(count)))
                    self.assertEqual({p["round"] for p in group}, {j})
                    self.assertEqual(len({(p["base"], p["mode"], p["order"]) for p in group}), count)

    def test_physical_kits(self):
        def check():
            r.validate_kits({k: r.inspect_kit(path) for k, path in self.kits.items()})
        check()
        path = self.kits["counter"]
        for name in ("emit", "check", "c11.sh", "prefix.h"):
            p = path/name
            old = p.read_bytes()
            p.write_bytes(old+b"x")
            with self.assertRaises(AssertionError):
                check()
            if name in ("c11.sh", "prefix.h"):
                seal(path)
                with self.assertRaises(AssertionError):
                    check()
            p.write_bytes(old)
            seal(path)
        self.kits["reset-clang"] = self.kits["reset-gcc"]
        with self.assertRaises(AssertionError):
            check()

    def test_emissions(self):
        r.check_emission("R", OLD, NEW, NEW)
        r.check_emission("E", OLD, OLD, OLD)
        for bad in (NEW+NEW, OLD+NEW, "foo"+NEW, NEW.replace("?v12", "?v2"),
                    NEW.replace(",t7,", ",t9,"), NEW.replace("6:9", "?"), OLD):
            with self.assertRaises(AssertionError):
                r.check_emission("R", OLD, bad, bad)
        with self.assertRaises(AssertionError):
            r.check_emission("R", OLD, NEW, NEW+"\n")
        with self.assertRaises(AssertionError):
            r.check_emission("E", OLD, NEW, NEW)
        _, code = r.emit(self.kits)
        code[7]["reset-clang"] += "changed"
        with self.assertRaises(AssertionError):
            r.build(self.kits, code, self.root/"app", "clang", "reset", r.programs()["R"], False)

    def collect(self, folder, second=False, san=False):
        def machine(cc):
            return json.loads((r.t.HERE/"first"/(cc+"-env.json")).read_text())["machine"]

        calls = []
        if not san:
            for cc in r.CC:
                for p in r.schedule(cc, r.SEEDS[second]):
                    value = 100
                    if p["mode"] == "reset":
                        value = 110 if p["base"] == "c" else (95 if p["order"] == "random" else 105)
                    pair = [(p["base"], 100, 8), (p["mode"], value, 32768)]
                    calls.extend(reversed(pair) if p["flip"] else pair)
        expected = iter(calls)
        probes = 0

        def invoke(exe, raw, result, *, timed):
            nonlocal probes
            n, m, limit, reps = array("Q", raw[:32])
            if not timed:
                self.assertEqual(reps, 0)
                probes += 1
                return 0, 0
            self.assertEqual((n, m, limit, reps), (4096, 4096, 128, 1024))
            self.assertEqual(len(result), 8*8*m)
            name, ns, peak = next(expected)
            self.assertEqual(exe.parent.name, name)
            return ns, peak

        with patch.object(r.t, "environment", machine), patch.object(r.native, "invoke", invoke), \
                patch.dict(r.os.environ), redirect_stdout(StringIO()):
            r.collect(self.kits, folder, second, san)
        self.assertIsNone(next(expected, None))
        self.assertEqual(probes, 74*(8 if san else 12))

    def corrupt(self, name, mutate):
        folder = self.root/"first"
        path, meta = folder/name, folder/"env.json"
        old, env = path.read_bytes(), meta.read_bytes()
        rows = r.native.read(path)
        mutate(rows)
        path.unlink()
        r.native.write(path, rows)
        with self.assertRaises(AssertionError):
            r.replay(folder)
        info = json.loads(env)
        info["hashes"][name] = r.digest(path.read_bytes())
        meta.write_text(json.dumps(info))
        with self.assertRaises((AssertionError, ValueError)):
            r.replay(folder)
        path.write_bytes(old)
        meta.write_bytes(env)

    def test_replay(self):
        self.collect(None, san=True)
        for second, name in enumerate(("first", "repeat")):
            folder = self.root/name
            self.collect(folder, second)
            with self.assertRaises(FileExistsError):
                r.collect({}, folder)
            with self.assertRaises(AssertionError):
                r.replay(folder, not second)
            for file in folder.iterdir():
                self.assertNotIn(str(self.root), file.read_text())
        a, b = r.replay(self.root/"first"), r.replay(self.root/"repeat", True)
        with redirect_stdout(StringIO()):
            r.report(self.root)
        self.assertEqual((len(a.builds), len(a.pairs), len(a.emitted)), (12, 32, 16))
        for pairs in a.pairs.values():
            self.assertEqual((len(pairs), sum(p.flip for p in pairs)), (48, 24))
        self.assertTrue(all(r.verdict(a, b).values()))
        for key in (("c", "c"), ("counter", "counter"), ("counter", "reset"), ("c", "reset")):
            b.pairs[("clang", *key, "random")] = [r.Pair(100, 111, 8, 32769, 0)]*48
        self.assertFalse(any(r.verdict(a, b).values()))
        self.corrupt("inputs.csv", lambda rows: rows[0].update(outputs="da"*32))
        self.corrupt("timing.csv", lambda rows: rows.pop())
        self.corrupt("timing.csv", lambda rows: rows[0].update(flip=1-int(rows[0]["flip"])))
        self.corrupt("timing.csv", lambda rows: rows[0].update(peak_base=0))
        self.corrupt("builds.csv", lambda rows: rows[0].update(source="da"*32))
        self.corrupt("builds.csv", lambda rows: rows[0].update(binary="xz"*32))
        self.corrupt("emitted.csv", lambda rows: rows[0].update(counter="da"*32))
        self.corrupt("emitted.csv", lambda rows: rows[-1].update({"reset-clang": "da"*32}))


if __name__ == "__main__":
    unittest.main()
