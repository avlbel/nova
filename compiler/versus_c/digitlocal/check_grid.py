"""Small checks of the boundary, paired schedules and stored artifacts without C tools."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import grid_time as run
from grid_time import grid, native, rt, trial
import local_cost as cost


class Grid(unittest.TestCase):
    def test_exact_intervals(self):
        for task in rt.TASKS:
            for n in grid.SMALL:
                rows = list(native.records(task, grid.sample(str(n), trial.SEEDS[0])))
                self.assertEqual(len(rows), n)
                want = (n-2, "closed") if n >= 2 else (0, "open")
                self.assertEqual(grid.suffix(task, native.packet(task, rows)), want)
            # One unresolved group keeps the whole scan open.
            for pos in (0, 1, 1024):
                events = [(1, 0, 0)] * 1026
                events[pos] = (1, 524287, 0)
                data = native.packet(task, list(native.records(task, events)))
                want = (pos, "closed") if task == "S" and pos else (1, "open")
                self.assertEqual(grid.suffix(task, data), want)
            # The spread over two partial sums closes, even though neither word alone does.
            for sign in (-1, 1):
                events = [(1, sign*x, -sign*x) for x in (4, 524286, 1, 0)]
                if task == "T":
                    events[1] = (1, sign*262142, -sign*524286)
                rows = list(native.records(task, events))
                self.assertEqual(grid.suffix(task, native.packet(task, rows)), (1, "closed"))

    def test_rare(self):
        seed = trial.SEEDS[0]
        samples = []
        for label in ("late", "early"):
            sample = list(grid.sample(label, seed))
            self.assertEqual(len(sample), grid.N)
            selected = [x for x in sample if x[0]]
            self.assertEqual(len(selected), 128)
            samples.append(selected)
        self.assertEqual(*samples)

    def test_schedule(self):
        with run.experiment():
            for seed in trial.SEEDS:
                got = Counter(tuple(row[k] for k in ("cc","task","order","app","ref","flip"))
                              for row in rt.schedule(seed))
                self.assertEqual(sum(got.values()), 13440)
                self.assertEqual(got, {(c,t,k,a,b,f):16 for c,t,k,(a,b),f
                                      in product(rt.CC,rt.TASKS,grid.ORDERS,run.PAIRS,(0,1))})
            self.assertEqual(rt.native.DRIVER, run.DRIVER)
            self.assertEqual(len(run.expected(run.sources())), 10)

    def test_machine_mismatch(self):
        # Both sessions match their own control. Retain the same object hashes
        # and change only the CPU in the second session.
        builds = {(c,t,m): {"object_hash":"x", "object_text":"99"}
                  for c,t,m in product(rt.CC,rt.TASKS,cost.MODES.values())}
        hashes = {f"{c}:{t}:{v}": "x"
                  for c,t,v in product(rt.CC,rt.TASKS,cost.MODES)}
        machines = [{"model name":cpu} for cpu in ("A","B")]
        sessions = [(machine,builds,{}) for machine in machines]
        costs = [(dict(machine=machine, objects_sha=hashes), {}) for machine in machines]
        with redirect_stdout(StringIO()), patch.object(rt, "replay", side_effect=sessions), \
                patch.object(cost.price, "replay", side_effect=costs):
            with self.assertRaisesRegex(AssertionError, "machine"):
                cost.audit(Path("."), Path("."))
        with self.assertRaisesRegex(AssertionError, "machine"):
            run.report(sessions)

    def test_costs(self):
        with cost.costs(), patch.object(rt.sp, "run", side_effect=AssertionError):
            p = cost.price
            sources, manifest = p.prepare()
            self.assertEqual(len(sources), 40)
            self.assertEqual(sum(item["decision"]["applied"] for item in manifest), 16)
            for seed in cost.SEEDS:
                plans = list(p.schedule(seed))
                self.assertEqual(Counter(row["phase"] for row in plans),
                                 {"generate":1280, "gcc":128, "clang":128})
                counts = Counter((r["phase"],r["task"],r["kind"],r["app"],r["flip"])
                                 for r in plans)
                self.assertTrue(all(v==(16 if k[0]=="generate" else 8) for k,v in counts.items()))
                rows = [dict(**r, ns0=100, ns1=110, cpu0=80, cpu1=90) for r in plans]
                for bad in (False, True):
                    with TemporaryDirectory() as work:
                        tmp = Path(work)
                        if bad:
                            rows[-1]["flip"] ^= 1
                        native.write(tmp/"pairs.csv", rows)
                        info = p.metadata(seed, manifest)
                        info["pairs"] = p.digest((tmp/"pairs.csv").read_bytes())
                        p.save(tmp/"env.json", info)
                        if bad:
                            with self.assertRaises(AssertionError):
                                p.replay(tmp, seed)
                        else:
                            _, groups = p.replay(tmp, seed)
                            self.assertEqual(len(groups), 56)
                            with redirect_stdout(StringIO()):
                                cost.report(groups)


if __name__=="__main__":
    unittest.main()
