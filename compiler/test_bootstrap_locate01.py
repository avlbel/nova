"""Experimental B4 profile refusals can identify a statement in a function."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class Locate(TestCase):
    def test_positions(self):
        with tempfile.TemporaryDirectory() as work:
            kit, exe = Path(work) / "kit", Path(work) / "locate"
            sp.run(["bash", "build_b4.sh", kit], cwd=LIB, check=True, timeout=240, stdout=sp.PIPE)
            cmd = ["bash", "build_locate.sh", kit, exe]
            sp.run(cmd, cwd=LIB, check=True, timeout=120)
            sp.run(["python3", "-S", "locate_check.py", "--examples", exe], cwd=LIB,
                   check=True, timeout=30, stdout=sp.PIPE)
