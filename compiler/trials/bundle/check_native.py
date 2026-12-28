"""Replay-only synthetic fixture. Never launch a compiler or write into the archive."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cases import TASKS, correct, digest
import native


class NativeReplay(unittest.TestCase):
    def make(self, programs):
        def fake_build(kit, folder, key, source, san):
            return dict(name=native.name(key), mode=key[0], task=key[1], idx=key[2],
                        ns=1, child_ns=1, size=1, source=native.source_hash(source), binary="05"*32)

        def fake_run(exe, raw, expected, *, timed):
            if not timed:
                return 0, 0
            return (121, 13) if exe.parent.name.startswith("b4_") else (100, 8)

        with patch.object(native.os, "sched_setaffinity"), \
                patch.object(native, "environment", return_value={"versions": {}}), \
                patch.object(native.sp, "check_output", return_value="fake"), \
                patch.object(native.sp, "run", side_effect=AssertionError("unexpected execution")), \
                patch.object(native, "checked_kit", return_value="fixture"), \
                patch.object(native, "build", side_effect=fake_build), \
                patch.object(native, "invoke", side_effect=fake_run):
            for folder, seed in zip(native.SERIES, native.SEEDS, strict=True):
                native.collect(None, native.ROOT/folder, seed, False, programs)

    def test_program_and_schedule(self):
        with TemporaryDirectory() as work, patch.object(native, "ROOT", Path(work)):
            programs = native.ROOT/"programs.json"
            (native.ROOT/"sealed.json").write_text(json.dumps({"kit": "fixture"}))
            body = json.dumps({task: [correct(task)] for task in TASKS})
            programs.write_text(body)
            self.make(programs)
            stats = native.results(programs)
            self.assertEqual(stats["b4", "E", 0], (1.21, 13))
            self.assertEqual(stats["nova", "R", 0], (1, 8))
            self.assertEqual(stats["c", "E", 0], (1, 8))
            folder = native.ROOT / native.SERIES[0]
            args = folder, native.SEEDS[0], programs
            programs.write_text(body+"\n")
            with self.assertRaises(AssertionError):
                native.replay(*args)
            programs.write_text(body)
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
