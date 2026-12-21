import unittest

import llvm_native
from versus_c.llvm01 import levels, short_passes as short, stage_cases


class ShortTests(unittest.TestCase):
    def test_isolated_settings(self):
        old = llvm_native.native_api
        text = stage_cases.BASE
        with levels.profiles(short.Short) as p:
            base = p.lower(text, "word")
            for mode in short.CANDIDATES:
                self.assertEqual(p.lower(text, mode), base)
                self.assertEqual(short.Short.settings[mode][0], 2)
                self.assertNotIn(mode, levels.SETTINGS)
        self.assertIs(llvm_native.native_api, old)

    def test_routes(self):
        self.assertEqual(short.ROUTE.replace(short.JUMP + ",", ""), short.LEAN)
        self.assertIn(short.JUMP, short.THREAD)
        self.assertNotIn(short.JUMP, short.LEAN)
        self.assertEqual(short.LEAN.count("loop-unroll"), 1)
