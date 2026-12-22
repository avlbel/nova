"""T17. Store reports on checked programs and measured C11 declarations."""

from pathlib import Path
import unittest
from unittest.mock import patch

from impact.samples import examples
from impact.store_delta import compare, snapshot
from nova01 import Compiler
import store_layout01 as layout

HERE = Path(__file__).parent
BEFORE, AFTER = examples()["layout"]


class StoreFacts(unittest.TestCase):
    def test_change_and_reverse(self):
        for before, after in ((BEFORE, AFTER), (AFTER, BEFORE)):
            changes = compare(before, after)["changes"]
            self.assertEqual(list(changes), ["leaf"])
            index, full = changes["leaf"]["before"][0], changes["leaf"]["after"][0]
            if before == AFTER:
                index, full = full, index
            self.assertEqual(index["selected"]["layout"], "Index")
            self.assertEqual(full["selected"]["layout"], "Full")
            self.assertGreater(
                full["selected"]["slot_bytes"], index["selected"]["slot_bytes"]
            )
            self.assertEqual(
                full["reason"], dict(code="nonzero_u32_id_unproved", pos="9:45")
            )
            self.assertNotIn("fallback", index)

    def test_disabled_and_relocated(self):
        self.assertEqual(compare(BEFORE, AFTER, False)["changes"], {})
        self.assertEqual(compare(BEFORE, "// moved\n" + BEFORE)["changes"], {})
        self.assertEqual(
            snapshot(BEFORE, False)["leaf"][0]["reason"]["code"], "disabled"
        )
        self.assertEqual(
            compare(BEFORE, BEFORE.replace("id: 1", "id: 2"))["changes"], {}
        )

    def test_multiple_and_renamed(self):
        renamed = (
            AFTER.replace("Task", "Branch")
            .replace("leaf", "child")
            .replace("tasks", "nodes")
        )
        entry = snapshot(renamed)["child"][0]
        self.assertEqual(entry["type"], "Store<Branch>")
        self.assertEqual(entry["reason"]["code"], "nonzero_u32_id_unproved")
        extra = BEFORE.replace("let h =", "var ys = Store<Task>(5)\n    let h =")
        rows = snapshot(extra)["leaf"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            [x["reason"]["code"] for x in rows], ["need_one_top_level_store"] * 2
        )
        self.assertNotEqual(rows[0]["site"], rows[1]["site"])

    def test_compiler_reasons(self):
        cases = [
            (
                AFTER.replace("id: 0", "id: tasks.read(tasks.find(0)).id"),
                "nonzero_u32_id_unproved",
            ),
            (BEFORE.replace("id: 1", "id: stable()"), "function_call"),
            (
                BEFORE.replace(
                    "return tasks.", "tasks.set_id(h, 7)\n    return tasks."
                ),
                "id_mutation",
            ),
            (
                BEFORE.replace("let h =", "var xs = Array<i32>()\n    let h ="),
                "other_container",
            ),
        ]
        for text, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(snapshot(text)["leaf"][0]["reason"]["code"], reason)

    def test_guards(self):
        for kind, scheme in (
            ("tree", "Dense"),
            ("world", "Birth"),
            ("cache", "Birth48"),
        ):
            src = (HERE / f"generalization/{kind}.nova").read_text()
            info = snapshot(src)["run"][0]
            self.assertEqual(info["selected"]["layout"], scheme)
            self.assertTrue(info["guards"])
            self.assertEqual(
                info["fallback"], snapshot(src, False)["run"][0]["selected"]
            )

    def test_no_store_no_process(self):
        with patch("store_layout01.run", side_effect=AssertionError):
            self.assertEqual(snapshot("fn x() {}"), {})

    def test_missing_or_invalid_size(self):
        for reply in (
            "",
            "nova_measure_0 B 0 0",
            "nova_measure_0 B 0 x",
            "nova_measure_0 B 0 12\nnova_measure_0 B 0 4",
        ):
            with patch("store_layout01.run", side_effect=["target", "", reply]):
                with self.assertRaises(OSError):
                    layout.sizes("", {"NLink"})

    def test_no_link_or_run(self):
        with patch("store_layout01.run", wraps=layout.run) as called:
            c = Compiler(BEFORE)
            layout.report(c, c.build(True))
        dump, compile_only, symbols = (c.args[0] for c in called.call_args_list)
        self.assertEqual(dump, ["cc", "-dumpmachine"])
        self.assertIn("-c", compile_only)
        self.assertEqual(symbols[0], "nm")
