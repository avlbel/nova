"""The extended proof is isolated, even for programs already using a compact Store."""
from pathlib import Path
import unittest

import compiler01
from compiler01 import Compiler, Error
from versus_c.queuebirth.extend import Extended, MODES, emit

ROOT = Path(compiler01.__file__).resolve().parent
QUEUES = ("access/bind1.nova", "access/bind2.nova", "trial1/queue.nova", "trial2/queue.nova")

# Reusing the same key must not revive the link retained by the new object.
SOURCE = """entity Item {
    key: usize
    id: usize
    parent: Item?
    next: Item?
}
fn cycle(limit: usize, cap: usize, key: usize) -> usize {
    var items = Store<Item>(cap)
    var i: usize = 0
    var prev: Item? = none
    while i < limit {
        items.delete(prev)
        var version: usize = 0
        version = i + 1
        let now = items.create(Item { key: key, id: version, parent: prev, next: items.find(key) })
        if items.has(items.read(now).parent) { return 1 }
        if items.has(items.read(now).next) { return 2 }
        prev = now
        i = i + 1
    }
    return i + 3
}
"""


def reference(text, compact=True):
    c = Compiler(text, compact=compact)
    return c.build(True), c.info


class QueueBirth(unittest.TestCase):
    def test_existing_four_sources(self):
        for name in QUEUES:
            text = (ROOT / "queue/entity" / name).read_text()
            with self.subTest(path=name):
                self.assertEqual(emit(text, "regular"), reference(text, False))
                baseline = reference(text)
                self.assertEqual(emit(text, "local"), baseline)
                self.assertEqual(baseline[1]["run"]["compact_store"]["layout"], "Local")
                for mode, layout in (("birth", "Birth"), ("packed", "Birth48")):
                    c = Extended(text, mode)
                    code = c.build(True)
                    self.assertIs(c._store_plan("run"), c._store_plans["run"])
                    actual = c.info["run"].copy()
                    plan = actual.pop("compact_store")
                    other = baseline[1]["run"].copy()
                    other.pop("compact_store")
                    self.assertEqual(actual, other)
                    self.assertEqual(plan["layout"], layout)
                    self.assertEqual(plan["generation"], "id")
                    guards = ["v_n <= UINT32_MAX"]
                    if mode == "packed":
                        guards.append("v_width <= 65536")
                    self.assertEqual(plan["guards"], guards)
                    self.assertIn("if (!(" + " && ".join(guards) + ")) return slow_run(", code)
                    # Physical cell size may change, logical capacity must not.
                    self.assertIn(f"NOVA_LIMIT(Slot_Store_0_Job), sizeof(Slot_{layout}_Store_0_Job)", code)
                    self.assertIn("NOVA_LIMIT(NLink), sizeof(NLocalLink)", code)

    def test_straight_line_evidence(self):
        for text in (
            SOURCE,
            SOURCE.replace("var version: usize = 0\n        version =", "let version ="),
            SOURCE.replace("id: version", "id: i + 1").replace("while i", "while false {}\n    while i"),
            SOURCE.replace("let now", "if cap == 0 { prev = none }\n        let now"),
            SOURCE.replace("let now", "while false { prev = none }\n        let now"),
        ):
            with self.subTest(text=text):
                self.assertEqual(reference(text)[1]["cycle"]["compact_store"]["layout"], "Local")
                for mode, layout in (("birth", "Birth"), ("packed", "Birth48")):
                    self.assertEqual(emit(text, mode)[1]["cycle"]["compact_store"]["layout"], layout)

    def test_physical_capacity(self):
        for size, layout, extra in (
            ("cap", "Birth48", ["v_cap <= 65536"]),
            ("cap * 2", "Birth48", ["v_cap <= 32768"]),
            ("65536", "Birth48", []),
            ("65537", "Birth", []),
            ("cap + 1", "Birth", []),
        ):
            with self.subTest(size=size):
                text = SOURCE.replace("Store<Item>(cap)", f"Store<Item>({size})")
                plan = emit(text, "packed")[1]["cycle"]["compact_store"]
                self.assertEqual(plan["layout"], layout)
                self.assertEqual(plan["guards"], ["v_limit <= UINT32_MAX", *extra])

    def unchanged(self, text):
        baseline = reference(text)
        for mode in ("birth", "packed"):
            self.assertEqual(emit(text, mode), baseline)
        return baseline[1]

    def test_local_does_not_prove_birth(self):
        # The nested loop restarts its id sequence during the same Store lifetime.
        nested = (SOURCE.replace("items.delete(prev)", "var j: usize = 0\n        while j < limit {\n"
                                 "            items.delete(prev)")
                  .replace("version = i + 1", "version = j + 1")
                  .replace("i = i + 1", "j = j + 1\n        }\n        i = i + 1"))
        for text in (
            nested,
            SOURCE.replace("version = i + 1", "version = 1"),
            SOURCE.replace("i = i + 1", "i = 0"),
            SOURCE.replace("i = i + 1", "i = i + 2"),
            SOURCE.replace("i = i + 1", "if cap == 3 { continue }\n        i = i + 1"),
            SOURCE.replace("prev = now", "items.delete(now)\n        prev = items.create(Item { "
                           "key: key, id: version, parent: now, next: none })"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.unchanged(text)["cycle"]["compact_store"]["layout"], "Local")

    def test_local_rejections(self):
        for text in (
            SOURCE.replace("version = i + 1", "version = i + 1\n        if cap > 0 { version = 1 }"),
            SOURCE.replace("version = i + 1", "if cap == 3 { i = 0 }\n        version = i + 1"),
            SOURCE.replace("prev = now", "items.set_id(now, 1)\n        prev = now"),
            SOURCE.replace("prev = now", "let alias = &i\n        prev = now"),
            SOURCE.replace("var i: usize", "var mirror = Store<Item>(cap)\n    var i: usize"),
            "fn one(v:usize)->usize{return v}\n"+SOURCE.replace("id: version", "id: one(version)"),
        ):
            with self.subTest(text=text):
                self.assertNotIn("compact_store", self.unchanged(text)["cycle"])

    def test_existing_plans_and_diagnostics(self):
        for task in ("world", "cache", "tree"):
            self.unchanged((ROOT / "generalization" / (task + ".nova")).read_text())
        for text in (SOURCE.replace("id: version", "id: true"),
                     SOURCE.replace("prev = now", "limit = 1"),
                     SOURCE.replace("prev = now", "let i = 0")):
            with self.assertRaises(Error) as original:
                reference(text)
            for mode in MODES[1:]:
                with self.assertRaises(Error) as candidate:
                    emit(text, mode)
                self.assertEqual(str(original.exception), str(candidate.exception))
