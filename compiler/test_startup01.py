import unittest

from versus_c.llvm01 import startup_layout as layout


class Startup(unittest.TestCase):
    def test_isolated(self):
        old = {
            "nova01.py": '"""Start"""\n\nimport argparse\nimport json\nimport subprocess\nimport sys\nfrom pathlib import Path\n\ndef base(t):\n    return t\n\n\ndef main():\n    pass\n\nif __name__ == "__main__":\n    sys.exit(main())\n',
            "ir01.py": "from nova01 import Compiler\n",
        }
        self.assertEqual(layout.variant(old, "stock"), old)
        self.assertIn("sys.modules", layout.variant(old, "alias")["nova01.py"])
        split = layout.variant(old, "split")
        self.assertNotIn("compiler01.py", old)
        self.assertNotIn("def base(", split["nova01.py"])
        self.assertIn("def base(", split["compiler01.py"])
        self.assertIn("def main(", split["nova01.py"])
        self.assertEqual(split["ir01.py"], "from compiler01 import Compiler\n")
        with self.assertRaises(ValueError):
            layout.variant(old, "other")

    def test_balance(self):
        from collections import Counter

        rows = list(
            layout.schedule(["x", "y"], layout.PAIRS, layout.CACHES, 24, 201405)
        )
        self.assertEqual(
            rows,
            list(layout.schedule(["x", "y"], layout.PAIRS, layout.CACHES, 24, 201405)),
        )
        totals = Counter(
            (r["case"], r["cache"], r["a"], r["b"], r["flip"]) for r in rows
        )
        self.assertEqual(set(totals.values()), {12})
        self.assertEqual(len(totals), 2 * 3 * 3 * 2)
