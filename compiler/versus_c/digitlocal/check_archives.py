"""Small artificial archives for the variable interval driver. No native tools."""
from contextlib import ExitStack
from itertools import count
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import grid_time as run
from grid_time import grid, native, rt


class Archive(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(run.experiment())
        stack.enter_context(patch.object(rt.sp, "Popen", side_effect=AssertionError))
        stack.enter_context(patch.object(rt, "environment", return_value={
            "os": "Linux", "python": "fake", "model name": "CPU", "flags": "test",
            "versions": dict.fromkeys(rt.TOOLS, "fake")}))
        stack.enter_context(patch.multiple(rt.os, sched_setaffinity=lambda *_: None,
                                          sched_getaffinity=lambda _: {0}))
        stack.enter_context(patch.object(rt, "text_size", return_value=2))
        stack.enter_context(patch.object(rt, "perf_counter_ns", side_effect=count(1)))
        stack.enter_context(patch.object(native, "cpu_time", side_effect=count(1)))
        stack.enter_context(patch.object(rt.sp, "run", self.run_command))
        synthetic = {(t, k): (pack("<QQ5q",0,grid.REPS[k],*([0]*5)),
                                dict(task=t,order=k,reps=grid.REPS[k]))
                     for t in rt.TASKS for k in grid.ORDERS}
        # Both module aliases are used during a measurement and replay respectively.
        stack.enter_context(patch.object(grid, "inputs", return_value=synthetic))
        stack.enter_context(patch.object(native, "inputs", return_value=synthetic))

    def run_command(self, cmd, **kwargs):
        if len(cmd) > 1:
            (kwargs["cwd"]/cmd[-1]).write_bytes(b"synthetic object")
            return
        reps = int.from_bytes(kwargs["input"][8:16], "little")
        mode = cmd[0].parent.name.split("_")[-1]
        ns, peak = (60, 10) if mode == "local" else (100, 8)
        out = pack("<QQ", ns*reps, peak) if reps else bytes(16)
        return rt.sp.CompletedProcess(cmd, 0, stdout=out, stderr=b"")

    def test_denominators(self):
        seed = run.trial.SEEDS[0]
        dest = self.root/"first"
        run.collect(seed,dest)
        _, builds, stats = rt.replay(dest,seed)
        self.assertEqual(len(builds),20)
        self.assertEqual(len(stats),420)
        self.assertEqual(stats["gcc","T","1025","local","window"],(.6,10,8))
        data = json.loads((dest/"env.json").read_text())
        self.assertEqual(data["reps"]["early"],128)
        self.assertEqual(data["reps"]["17"],65536)
        for table, field, value in (("inputs","reps","44"), ("builds","trace","cc"),
                                    ("timing","ref","other"), ("timing","ns_app","0")):
            path = dest/(table+".csv")
            saved = path.read_bytes()
            rows = native.read(path)
            rows[-1][field] = value
            path.unlink()
            native.write(path,rows)
            info = dict(data, hashes=dict(data["hashes"]))
            info["hashes"][table] = grid.digest(path.read_bytes())
            (dest/"env.json").write_text(json.dumps(info))
            with self.assertRaises((AssertionError,ValueError)):
                rt.replay(dest,seed)
            path.write_bytes(saved)


if __name__ == "__main__":
    unittest.main()
