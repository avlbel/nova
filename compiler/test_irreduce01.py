"""Direct transfer of the independent sum and reservation experiments."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import flow01
from ir01 import optimize
from test_effects01 import trapped
from test_integration01 import BIND, command
from test_ircount01 import FILTER, SIMPLE, TALLY
from test_native01 import execute
from test_reduction01 import STEP
from versus_c.integration.reduction import lower

SENSOR = (Path(__file__).parent / "versus_c/integration/sensor.nova").read_text()


class IntegratedReductions(unittest.TestCase):
    def test_one_analysis(self):
        for stream, reserve in (
            (True, None),
            (False, None),
            (False, "plain"),
            (False, "view"),
        ):
            with patch.object(flow01, "plan", wraps=flow01.plan) as select:
                c, graphs = optimize(
                    SENSOR,
                    prove_sum=True,
                    prove_count=True,
                    stream=stream,
                    reserve=reserve,
                )
            self.assertEqual(select.call_count, 1)
            t = c.trace["calibrate"]
            self.assertEqual(t["sum_bounds"], [{"site": "13:17", "upper": 3031}])
            self.assertEqual(t["count_sites"], ["14:40"])
            self.assertEqual(t["fused"], stream)
            self.assertEqual(t["storage_bits"], 16)
            (add,) = [
                op for op in graphs["calibrate"].ops if op.proof == "capacity bound"
            ]
            self.assertEqual(add.risks, ("overflow",))
            self.assertIsNotNone(add.guard)
            self.assertNotIn(
                graphs["calibrate"].sites[add.id], c.plans["calibrate"].safe
            )
            self.assertEqual("reserve" in t, bool(reserve))
            if reserve:
                self.assertTrue(t["reserve"]["applied"])
                self.assertEqual(
                    t["reserve"].get("snapshot"),
                    "samples" if reserve == "view" else None,
                )

    def test_reference(self):
        for stream, reserve in (
            (True, None),
            (False, None),
            (False, "plain"),
            (False, "view"),
        ):
            for count in (False, True):
                for pack in (False, True):
                    for proof in (False, True):
                        src = SIMPLE + "\n" + SENSOR + "\n" + BIND
                        c, _ = optimize(
                            src,
                            compact=True,
                            prove_count=count,
                            prove_sum=proof,
                            pack=pack,
                            stream=stream,
                            reserve=reserve,
                        )
                        code, sites, bulk = lower(
                            src,
                            pack=pack,
                            stream=stream,
                            count=count,
                            bounded=proof,
                            reserve=bool(reserve),
                            snapshot=reserve == "view",
                        )
                        self.assertEqual(c.build(True), code)
                        for name, t in c.trace.items():
                            self.assertEqual("sum_bounds" in t, proof)
                            if proof:
                                self.assertEqual(
                                    t["sum_bounds"],
                                    [
                                        {"site": s, "upper": u}
                                        for k, s, u in sites
                                        if k == name
                                    ],
                                )
                            if reserve:
                                self.assertEqual(t["reserve"]["applied"], name in bulk)
                                if name == "run":
                                    self.assertEqual(
                                        t["reserve"]["keep"], "compact_store"
                                    )

    def test_reject(self):
        for text in (
            TALLY,
            FILTER,
            SIMPLE.replace(STEP, STEP + "\n        hash = hash + 1"),
            SIMPLE.replace("hash: usize = 0", "hash: usize = 1"),
            SIMPLE.replace(STEP, "hash = hash + count"),
            SIMPLE.replace(" % 251", ""),
            SIMPLE.replace("j = j + 1", "j = j + 2"),
        ):
            base, _ = optimize(text)
            c, _ = optimize(text, prove_sum=True)
            self.assertEqual(c.build(True), base.build(True))
            self.assertFalse(any(t["sum_bounds"] for t in c.trace.values()))
        for text in (
            TALLY,
            FILTER,
            SIMPLE.replace("events[i] % 251", "100 / events[i]"),
        ):
            c, _ = optimize(text, reserve="view")
            self.assertEqual(c.build(True), optimize(text)[0].build(True))
            for t in c.trace.values():
                self.assertFalse(t["reserve"]["applied"])
                self.assertTrue(t["reserve"]["keep"])

    def test_accumulations(self):
        two = SIMPLE.replace("var j:", "var other: usize = 0\n    var j:").replace(
            STEP, STEP + "\n        other = keys[j] + other"
        )
        c, _ = optimize(two, reserve="view", prove_sum=True)
        self.assertEqual(len(c.trace["summary"]["sum_bounds"]), 2)
        raised = two.replace(STEP, STEP + "\n        hash = 13")
        c, _ = optimize(raised, prove_sum=True)
        self.assertEqual(len(c.trace["summary"]["sum_bounds"]), 1)
        self.assertIn('"overflow","17:16"', c.done["summary"])

    def test_guard(self):
        wide = SIMPLE.replace("% 251", "% 9223372036854775809")
        call = "size_t a[]={1ULL<<63,1ULL<<63};Array_0_usize e={.len=2,.data=a};fn_summary(&e)"
        for opts in (dict(stream=True), dict(reserve="view"), {}):
            c, _ = optimize(wide, prove_sum=True, **opts)
            for cap, msg in (
                (1, "6:9: Nova trap: stack capacity"),
                (2, "16:16: Nova trap: overflow"),
            ):
                self.assertEqual(
                    trapped(f"#define NOVA_CAP {cap}\n" + c.build(True), call),
                    (-6, (msg + "\n").encode()),
                )
            code = optimize(SENSOR, prove_sum=True, prove_count=True, **opts)[0].build(
                True
            )
            execute(
                "#define NOVA_STATIC_STACKS\n#define NOVA_CAP 4\n" + code,
                """
int main(void){
    size_t a[]={0,1009,1008,SIZE_MAX};
    Array_0_usize e={.len=0,.data=NULL};
    if(fn_calibrate(&e)!=0)return 1;
    e.data=a;
    size_t value=0;
    for(e.len=1;e.len<=4;e.len++){
        size_t k=3*(a[e.len-1]%1009)+7;
        value+=k+(k>1700);
        if(fn_calibrate(&e)!=value)return 2;
    }
    return 0;
}
""",
            )

    def test_options(self):
        for opts in (
            dict(fuse_lookup=True, prove_sum=True),
            dict(reserve="x"),
            dict(reserve="plain", stream=True),
            dict(reserve="view", fuse_lookup=True),
            dict(reserve="view", eliminate=False),
            dict(prove_sum=True, eliminate=False),
        ):
            with self.assertRaises(ValueError):
                optimize(SENSOR, **opts)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "task.nova"
            path.write_text(SENSOR)
            for flags in (
                "--ir-sum",
                "--ir-reserve view",
                "--opt-ir --ir-reserve xyz",
                "--opt-ir --no-ir-eliminate --ir-sum",
                "--opt-ir --no-ir-eliminate --ir-reserve view",
                "--opt-ir --ir-fusion lookup --ir-sum",
                "--opt-ir --ir-reserve view --ir-fusion stream",
                "--opt-ir --ir-reserve view --ir-reserve plain",
                "--opt-ranges --ir-sum",
            ):
                self.assertEqual(
                    command(path, "--library", "--check", *flags.split()).returncode, 2
                )
            result = command(
                path,
                "--library",
                "--inspect",
                "--opt-ir",
                "--ir-reserve",
                "view",
                "--ir-sum",
            )
            info = json.loads(result.stdout)["calibrate"]["ir"]
            self.assertEqual(info["reserve"]["snapshot"], "samples")
            self.assertNotIn("count_sites", info)
            self.assertEqual(info["sum_bounds"], [{"site": "13:17", "upper": 3031}])
