"""First-error predictions are checked independently of B4 admission."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ReferenceDiagnostics(TestCase):
    def test_precedence(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "precedence_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("mutability first would change 256 of 1152", run.stdout)
        # 1357 cases include 28 structural exclusions and 3 out-of-range literals.
        # Only the remaining 1326 are repeated with one missing slot.
        self.assertIn("requests 2683 {0: 31,", run.stdout)
        self.assertIn("9: 1326}", run.stdout)

    def test_return_flow(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "flow_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("'frozen': 23, 'moves': 9, 'previous': 1326", run.stdout)
        self.assertIn("'matrix': 2000, 'nest': 3125", run.stdout)
        self.assertIn("requests 13052 {0: 29, 1: 700,", run.stdout)
        self.assertIn("6: 502, 7: 277, 8: 70, 9: 6516}", run.stdout)

    def test_owner_transfers(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "move_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("'manual': 32, 'move-matrix': 768, 'nested': 1280", run.stdout)
        self.assertIn("sites {1: 773, 2: 307, 3: 60, 4: 5}", run.stdout)
        self.assertIn("requests 18386 {0: 28,", run.stdout)
        self.assertIn("9: 9766, 12: 1153}", run.stdout)

    def test_reference_command(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "refs_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("commands 32 {'E_ESCAPE': 4, 'E_MOVE': 6, 'E_TYPE': 10, 'ok': 12}", run.stdout)
        self.assertIn("commands 41 {'E_MOVE': 8, 'E_TYPE': 6, 'ok': 15, 'unknown': 12}", run.stdout)
        self.assertIn("arguments and write errors ok", run.stdout)

    def test_reference_cost_evidence(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "refs_time.py", "--match", LIB / "refs-results"],
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        for group in ("ok", "error", "retry"):
            for order in ("ab", "ba"):
                for key in ("gcc", "clang"):
                    self.assertIn(f"\n{group} {order} {key} ", run.stdout)

    def test_reference_element_loans(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "loan_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("commands 16 {'E_BORROW': 5, 'E_MOVE': 2,", run.stdout)
        self.assertIn("'E_MUT': 1, 'E_TYPE': 1, 'ok': 3, 'unknown': 4}", run.stdout)
        self.assertIn("commands 7 {'E_BORROW': 5, 'unknown': 2}", run.stdout)

    def test_reference_branch_loans(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "path_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("sources 5190 {'frozen': 32, 'fork': 2548,", run.stdout)
        self.assertIn("answers {'E_BORROW': 3427,", run.stdout)
        self.assertIn("requests 10413 {0: 7, 1: 543,", run.stdout)
        self.assertIn("9: 5215, 12: 94, 13: 3431}", run.stdout)

    def test_reference_paths_command(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "refs_paths.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("commands 32 {'E_BORROW': 12,", run.stdout)
        self.assertIn("'E_TYPE': 3, 'ok': 13, 'unknown': 1}", run.stdout)
        self.assertIn("commands 11 {'E_BORROW': 4, 'E_MOVE': 4, 'ok': 3}", run.stdout)
        self.assertIn("commands 8 {'E_MOVE': 4, 'ok': 3, 'unknown': 1}", run.stdout)
        self.assertIn("commands 56 {'E_ESCAPE': 12, 'E_MOVE': 16, 'ok': 28}", run.stdout)
        self.assertIn("commands 48 {'E_ESCAPE': 16, 'E_TYPE': 8, 'ok': 24}", run.stdout)
        self.assertIn("commands 11 {'E_TYPE': 4, 'ok': 7}", run.stdout)
        self.assertIn("commands 41 {'E_TYPE': 2, 'ok': 13, 'unknown': 26}", run.stdout)

    def test_reference_continuation_rank(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "rank_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("cases 7879 pairs 187668 reached 47040", run.stdout)
        self.assertIn("extra without order 540 bound 2676 entry 6426", run.stdout)

    def test_reference_owner_index(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "index_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("labeled 270 seed 2611", run.stdout)
        self.assertIn("requests 613 {0: 11, 1: 49,", run.stdout)
        self.assertIn("sha256 04bacc8a6d8b29ac90ee583407dadb1d5415328832e856def3bd3b5e7adc99b4", run.stdout)

    def test_reference_interval_queries(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "span_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("mixed 12", run.stdout)
        self.assertIn("requests 769 {0: 11, 1: 65,", run.stdout)
        self.assertIn("sha256 6c222bfb424178c3d463ff17c12667d211cfc1d97c3376e2b0f7f50d4df0a34a", run.stdout)

    def test_unit_transfers(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "unit_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("('pairs', 'E_MOVE'): 16, ('pairs', 'ok'): 16", run.stdout)
        self.assertIn("requests 359 {0: 49, 1: 103, 7: 72, 9: 40, 12: 95}", run.stdout)
        self.assertIn("sha256 fccec1d007f9336d1f896ed7479b6c11639b6c66934b90107570dc192f7d05fe", run.stdout)

    def test_bound_call_substitution(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "substitute_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("frozen 48 {'E_ESCAPE': 16, 'E_TYPE': 8, 'ok': 24}", run.stdout)
        self.assertIn("matrix 4608", run.stdout)
        self.assertIn("widths 72 {'ok': 72}", run.stdout)
        self.assertIn("outside 26", run.stdout)

    def test_record_selectors(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "record_roots_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("directed 11 {'E_TYPE': 4, 'ok': 7}", run.stdout)
        self.assertIn("matrix 4608", run.stdout)
        self.assertIn("outside 29 {'outside': 29}", run.stdout)
