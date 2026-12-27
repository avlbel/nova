"""One checked addition on a completed guard, only on the private B4 path."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class CheckedCount(TestCase):
    def test_counter(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            seed, kit = root / "base", root / "counter"
            sp.run(["bash", "build_b4.sh", seed], cwd=LIB, check=True, stdout=sp.PIPE, timeout=240)
            sp.run(["bash", "build_counter.sh", seed, kit], cwd=LIB, check=True, timeout=240)
            for body, change in (
                ("n=n+1", True), ("n=n+2", False), ("n=seed+1", False), ("n=1+n", False),
                ("n=n+1}else{n=n+2", False), ("n=n+1\nn=n+1", False)
            ):
                src = ("fn count(seed:usize,enabled:bool)->usize {\n var n=seed\n if enabled {" +
                       body + "}\n return n\n}").encode()
                old, new = (sp.check_output([p / "emit", "--diagnostics=json"], input=src, timeout=10)
                            for p in (seed, kit))
                self.assertEqual(new != old, change)
                if change:
                    self.assertIn(b"""nv_unsigned(v16,'+',t1,"3:16")""", new)
                    self.assertNotIn(b"if(t1)", new)
