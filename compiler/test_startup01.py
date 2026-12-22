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

    def test_graph_does_not_load_cli(self):
        from pathlib import Path
        import subprocess
        import sys

        src = """
import sys
import ir01
assert 'nova01' not in sys.modules
import nova01
import compiler01
assert ir01.Compiler is compiler01.Compiler
assert ir01.Function is compiler01.Function
for name in 'Compiler Error Function Value Node Parser base inner owner unique deref borrowed ctype'.split():
    assert getattr(nova01, name) is getattr(compiler01, name), name
"""
        subprocess.run(
            [sys.executable, "-S", "-c", src], cwd=Path(__file__).parent, check=True
        )

    def test_isolated_layout_overrides(self):
        from pathlib import Path
        import subprocess
        import sys

        src = """
import tree_layouts as tree
for layout in ("Local", "Index", "Dense"):
    assert "} Slot_" + layout + "_Store_0_Branch;" in tree.kernel(layout), layout
from type_study import prototype as study
for kind, fields in study.DOMAINS.items():
    for mode in ("fixed", "auto", "range"):
        text=study.source(kind,mode)
        code,storage,_=study.compile_study(text,mode)
        for key in fields:
            assert f'uint{storage[key]}_t f_{key};' in code, (kind, mode, key)
"""
        subprocess.run(
            [sys.executable, "-S", "-c", src],
            cwd=Path(__file__).parent / "versus_c",
            check=True,
        )

    def test_short_commands_do_not_request_external_tools(self):
        from pathlib import Path
        import subprocess
        import sys

        # Observe direct CLI imports without assuming which support modules
        # the Python standard library itself happens to import.
        src = """
import builtins, sys
real = builtins.__import__
seen = set()
def observe(name, context=None, *args, **kwargs):
    if context and context.get('__name__') == 'nova01' and name in ('json', 'subprocess'):
        seen.add(name)
    return real(name, context, *args, **kwargs)
builtins.__import__ = observe
import nova01
assert nova01.main() == 0
assert seen == ({'json'} if '--inspect' in sys.argv else set()), seen
"""
        root = Path(__file__).parent
        for args in (["--check"], ["--emit-c", "--opt-ir"], ["--inspect"]):
            with self.subTest(args=args):
                subprocess.run(
                    [
                        sys.executable,
                        "-S",
                        "-c",
                        src,
                        *args,
                        "examples/v01/compact.nova",
                    ],
                    cwd=root,
                    stdout=subprocess.DEVNULL,
                    check=True,
                )

    def test_external_failure(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from pathlib import Path
        import subprocess
        from unittest.mock import patch
        import nova01

        source = Path(__file__).parent / "examples/v01/compact.nova"
        failure = subprocess.CalledProcessError(9, ["cc"])
        with (
            patch("sys.argv", ["nova01.py", str(source)]),
            patch("subprocess.run", side_effect=failure) as invoke,
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(nova01.main(), 1)
        invoke.assert_called_once()
        self.assertIn(str(failure), err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
