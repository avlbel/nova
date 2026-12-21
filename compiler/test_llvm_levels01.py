import unittest

import llvm_native
from versus_c.llvm01 import levels, record_word, stage_cases


class Levels(unittest.TestCase):
    def test_scoped(self):
        old = llvm_native.native_api
        with self.assertRaisesRegex(ValueError, "bogus"):
            with levels.profiles() as p:
                self.assertIsNot(llvm_native.native_api, old)
                p.lower("", "bogus")
        self.assertIs(llvm_native.native_api, old)

    def test_choice_keeps_source_ir(self):
        with levels.profiles() as p:
            for case in ("compact", "refusal", "mixed32"):
                text = stage_cases.sources()[case]
                expected = record_word.lower(text, "word")
                for choice in p.MODES[1:]:
                    self.assertEqual(p.lower(text, choice), expected)
                    self.assertEqual(p.mode, choice)
                self.assertEqual(p.lower(text, "llvm"), record_word.lower(text, "llvm"))

    def test_separate_settings(self):
        self.assertEqual(levels.SETTINGS["word"], (2, b"default<O2>", False))
        self.assertEqual(levels.SETTINGS["less"], (1, b"default<O2>", False))
        self.assertEqual(levels.SETTINGS["o1"], (2, b"default<O1>", False))
        self.assertEqual(levels.SETTINGS["hint"], (2, b"default<O1>", True))
        self.assertIn(b"loop-unroll<O2>", levels.SETTINGS["tail"][1])

    def test_edit_observable_and_local(self):
        for name in ("compact", "dense32", "mixed32"):
            original = stage_cases.sources()[name]
            self.assertEqual(stage_cases.edit(name, 0), original)
            changed = stage_cases.edit(name, 1)
            self.assertNotEqual(changed, original)
            self.assertEqual(
                changed.replace("item.stock > 1", "item.stock > 0", 1), original
            )
            self.assertIn("item.stock > true", stage_cases.edit(name, None))
