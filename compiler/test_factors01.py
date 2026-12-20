"""Keep the ablation about schedule and width, preserving checked fallbacks."""

import unittest
from versus_c.records.bench import source
from versus_c.records.prefixpass import Forward
from versus_c.records.factors import MODES


class FactorTests(unittest.TestCase):
    def test_schedule(self):
        for changed in (False, True):
            text = source("page", changed)
            ref = Forward(text)
            code = ref.build(True)
            for name, cls in MODES.items():
                compiler = cls(text)
                variant = compiler.build(True)
                self.assertEqual(compiler.info, ref.info)
                self.assertEqual(
                    variant.split("} else {")[-1], code.split("} else {")[-1]
                )
                self.assertEqual(
                    compiler.plans["run"]["guard"], ref.plans["run"]["guard"]
                )
                fast = compiler.done["run"].split("} else {")[0]
                self.assertEqual(fast.count("for(;;){"), 3 if name == "three" else 2)
                self.assertEqual(
                    fast.count("].f_address"),
                    dict(three=2, two=2, shared=1, direct=2, word=2)[name],
                )
                self.assertEqual(
                    fast.count("size_t call_arg_"), 2 if name == "word" else 0
                )
                self.assertNotIn("uint32_t", fast)
                self.assertEqual(len(compiler.inlined), 2 if name == "word" else 0)

    def test_refusal(self):
        for cls in MODES.values():
            for text in (source("raster"), source("page").replace("v /", "(v + 1) /")):
                compiler = cls(text)
                compiler.build(True)
                self.assertNotIn("control", compiler.plans.get("run", {}))
