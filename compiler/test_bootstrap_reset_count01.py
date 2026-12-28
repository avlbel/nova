"""Private B4 build only. A reset masks the old word as well as the increment."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from test_bootstrap_expr01 import LIB


class CheckedReset(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            seed, kit = folder/"base", folder/"local"
            sp.run(["bash","build_b4.sh", seed], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=240)
            cmd = ["bash","build_reset_count.sh", seed, kit]
            sp.run(cmd, cwd=LIB, check=True, timeout=240)
            self.assertEqual(sp.run(cmd, cwd=LIB, capture_output=True, timeout=15).returncode, 2)
            sp.run(["sha256sum", "--strict", "--check", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
            for body, expected in (
                ("n=n+1}else{n=0", b"""?v15:0,'+',t1,"2:8");"""),
                ("n=0}else{n=n+1", b"""?0:v15,'+',!t1,"2:17");"""),
                ("n=n+2}else{n=0", None),
                ("n=v+1}else{n=0", None),
                ("n=n+1}else{n=1", None),
                ("n=n+1\nn=n+1}else{n=0", None),
            ):
                text = ("fn trial(b:bool,v:usize)->usize{var n=v\nif b{" + body + "}\nreturn n}\n").encode()
                old, new = (sp.check_output([p/"emit", "--diagnostics=json"], input=text, timeout=10)
                            for p in (seed, kit))
                if expected is None:
                    self.assertEqual(new, old)
                else:
                    self.assertIn(b"if(t1)", old)
                    self.assertNotIn(b"if(t1)", new)
                    self.assertIn(expected, new)

    def test_measurement(self):
        for script in ("reset_count_controls.py", "reset_count_time.py"):
            p = sp.run([sys.executable, "-BS", script], cwd=LIB, text=True,
                       capture_output=True, timeout=30)
            self.assertEqual(p.returncode, 0, (p.stdout, p.stderr))
