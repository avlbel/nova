"""Check the editor's lexical vocabulary without requiring Node or VS Code."""

import json
from pathlib import Path
import re
import unittest

import syntax01

EDITOR = Path(__file__).resolve().parents[1] / "editors" / "vscode"


class HighlightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = json.loads((EDITOR / "package.json").read_text(encoding="utf-8"))
        cls.contributes = manifest["contributes"]
        grammar = cls.contributes["grammars"][0]
        cls.tm = json.loads((EDITOR / grammar["path"]).read_text(encoding="utf-8"))

    def test_registration(self):
        (language,) = self.contributes["languages"]
        (grammar,) = self.contributes["grammars"]
        self.assertEqual(language["extensions"], [".nova"])
        self.assertEqual(language["id"], grammar["language"])
        self.assertEqual(grammar["scopeName"], self.tm["scopeName"])

    def test_vocabulary(self):
        # Keep word lists in the portable regex subset shared by re and Oniguruma.
        words = set()
        for rule in self.tm["patterns"]:
            if not rule.get("name", "").startswith(
                ("keyword.control.", "storage.", "constant.language.")
            ):
                continue
            pattern = rule["match"]
            names = re.findall(syntax01.ident, pattern.replace(r"\b", ""))
            for name in names:
                self.assertRegex(name, pattern)
                self.assertNotRegex("_" + name, pattern)
                self.assertNotRegex(name + "0", pattern)
                self.assertNotIn(name, words)
                words.add(name)
        self.assertEqual(words, syntax01.reserved)

    def test_operators(self):
        (rule,) = (
            p
            for p in self.tm["patterns"]
            if p.get("name", "").startswith("keyword.operator.")
        )
        for op in set(syntax01.prec) | {"->", "=", "!", "&"}:
            self.assertEqual(re.findall(rule["match"], op), [op])
