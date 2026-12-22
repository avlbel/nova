"""An unroll request must not weaken the checked neighbor proof."""

import unittest

from versus_c.llvm01 import stage_cases, unroll

CODE = stage_cases.sources()["adjacent"]


class UnrollTests(unittest.TestCase):
    def setUp(self):
        self.p = unroll.Profile()

    def test_only_back_edge(self):
        for text in (
            CODE,
            CODE.replace("read", "idx").replace("stock", "code"),
            CODE.replace("items[read + 1]", "items[read + 2]"),
        ):
            plain = self.p.lower(text, "current")
            for mode in unroll.CANDIDATES:
                out = self.p.lower(text, mode)
                self.assertEqual(out.count(", !llvm.loop !0"), 1)
                body, meta = out.split("!0 = distinct")
                self.assertEqual(body.replace(", !llvm.loop !0", ""), plain)
                self.assertIn(
                    "llvm.loop.unroll.disable"
                    if mode == "single"
                    else 'llvm.loop.unroll.count", i32 4',
                    meta,
                )
                (edge,) = [line for line in body.splitlines() if "!llvm.loop" in line]
                target = edge.split("%")[1].split(",")[0]
                self.assertLess(body.index("\n" + target + ":"), body.index(edge))

    def test_no_proof(self):
        modules = stage_cases.sources()
        for text in (
            CODE.replace("return write", "return read"),
            CODE.replace("read + 1 <", "read + 2 <"),
            CODE.replace("id: i32", "id: bool"),
            *(modules[k] for k in ("flags", "interval", "refusal")),
        ):
            for mode in unroll.CANDIDATES:
                self.assertEqual(
                    self.p.lower(text, mode), self.p.lower(text, "current")
                )

    def test_distinct_loops(self):
        extra = CODE[CODE.index("fn work(") :].replace("fn work(", "fn copy(")
        ir = self.p.lower(CODE + "\n" + extra, "quad")
        self.assertEqual(ir.count("!llvm.loop !"), 2)
        self.assertIn("!1 = distinct !{!1,", ir)


class MatrixTests(unittest.TestCase):
    def test_placements_are_independent(self):
        from versus_c.llvm01 import unroll_matrix as matrix

        focus = list(matrix.focus())
        self.assertEqual(len(focus), 72)
        self.assertEqual(len(set(focus)), len(focus))
        for mode in matrix.VARIANTS:
            self.assertIn(("c32", f"{mode}0"), focus)
            self.assertIn(("c0", f"{mode}32"), focus)
            self.assertIn((f"{mode}0", f"{mode}0"), focus)
        for mode in unroll.CANDIDATES:
            pairs = list(matrix.comparisons(mode, ("c", "llvm", "current")))
            self.assertEqual(len(pairs), 28)
            self.assertEqual(len(set(pairs)), len(pairs))
            self.assertIn(("c16", f"{mode}48"), pairs)

    def test_gate_requires_worst_position_and_all_controls(self):
        from versus_c.llvm01.unroll_matrix import gate

        keys = [
            (d, t, f"{n}-{k}")
            for d in range(3)
            for t in range(2)
            for n in range(3)
            for k in range(3)
        ]
        data = {
            m: dict.fromkeys(keys, 0.9)
            for m in ("c", "gcc", "clang", "llvm", "joint", "route", "current")
        }
        self.assertEqual(gate(data, 32768), (18, 54, []))
        data["c"][keys[0]] = 1.26
        data["gcc"][keys[1]] = 1.11
        data["clang"][keys[4]] = 1.12
        data["current"] = dict.fromkeys(keys, 1.01)
        self.assertEqual(
            gate(data, 32769), (16, 54, ["memory", "max c", "median current"])
        )


class PhaseTests(unittest.TestCase):
    def test_exact_masks_and_original_input(self):
        from versus_c.llvm01 import phase_cases as phase
        from versus_c.llvm01 import varied_cases as vc

        original = dict(vc.inputs("adjacent", 4096, 1))["regular"]
        cases = phase.samples()
        self.assertEqual(len(cases), 8)
        self.assertEqual(cases["4096-regular"][0], original)
        for i, name in enumerate(phase.ORDERS):
            x, y, reps = cases[name]
            self.assertEqual((len(x), y[0], reps), (4096, 511, 512))
            self.assertEqual(
                [j for j in range(4095) if x[j] >> 32 != x[j + 1] >> 32],
                list(range(i, 4088, 8)),
            )
            self.assertEqual(y[1:512], x[i:4088:8])
            self.assertEqual(y[512:], x[511:])

    def test_pair_count(self):
        from versus_c.llvm01 import phase_cases as phase

        pairs = list(phase.comparisons())
        self.assertEqual(len(pairs), 64)
        self.assertEqual(len(set(pairs)), len(pairs))
        for pair in (
            ("current16", "quad16"),
            ("c32", "current16"),
            ("c16", "quad48"),
            ("current48", "current48"),
            ("c32", "c32"),
        ):
            self.assertIn(pair, pairs)
