"""An updated prefix cannot narrow a field in the original suffix."""

from pathlib import Path
import unittest

from intervals01 import FULL
from ir01 import optimize
from versus_c.integration.field_range import analyze

HERE = Path(__file__).parent / "versus_c"
SHELF = (HERE / "integration/shelf.nova").read_text()
CLOCK = (HERE / "integration/clock.nova").read_text()
MUTATE = """
fn replace(b: &mut Array<Bin>) {
    b[0] = Bin { location: 65536 }
}
"""


def facts(text):
    compiler, graphs = optimize(text, compact=True)
    (name,) = [k for k in compiler.done if k in {"classify", "split", "run"}]
    graph = graphs[name]
    return graph, analyze(graph)


class FieldRange(unittest.TestCase):
    def test_bounds(self):
        for text, expected in (
            (SHELF, [("location", 5, 24569)]),
            (CLOCK, [("second", 0, 86399), ("second", 0, 86399), ("sequence", 0, 256)]),
            *(
                ((HERE / "records" / f"{key}.nova").read_text(), pairs)
                for key, pairs in {
                    "page": [("address", 0, 16777230)] * 2,
                    "fare": [("amount", 0, 4095 * 1023 + 511)] * 2,
                    "raster": [("luma", 0, 255)] * 2,
                    "telemetry": [("amplitude", 0, 1044225), ("line", 0, 4095)],
                }.items()
            ),
        ):
            graph, found = facts(text)
            self.assertEqual(
                [(graph.ops[f.read].tag, *f.interval) for f in found], expected
            )
            for f in found:
                self.assertEqual(graph.ops[f.read].interval, FULL)
                self.assertEqual(graph.ops[f.limit].id, 0)
                self.assertEqual(graph.ops[f.store].root, graph.ops[f.read].root)
                self.assertLess(f.store, f.read)
                self.assertEqual(graph.ops[f.counter].op, "var")
        ir, site = facts(SHELF)
        self.assertEqual(ir.ops[site[0].counter].tag, "q")

    def test_kill_and_refuse(self):
        for src in (
            SHELF.replace("bins[p] =", "bins[0] ="),
            SHELF.replace("bins[q]", "bins[p]"),
            SHELF.replace("bins[q]", "bins[q + 1]"),
            SHELF.replace("p: usize = 0", "p: usize = 1"),
            SHELF.replace("q: usize = 0", "q: usize = 1"),
            SHELF.replace("p + 1", "p + 2"),
            SHELF.replace("p + 1", "p + 0"),
            SHELF.replace("p < keys.len", "p <= keys.len"),
            SHELF.replace("let rack", "if p == 3 { break }\n        let rack"),
            SHELF.replace("let rack", "if p == 3 { continue }\n        let rack"),
            SHELF.replace("let rack", "p = p + 1\n        let rack"),
            SHELF.replace("zones[q]", "q = q + 1\n        zones[q]"),
            SHELF.replace("rack * 12 + 5", "keys[p]"),
            SHELF.replace(
                "zones[q]", "bins[q] = Bin { location: 0 }\n        zones[q]"
            ),
            SHELF.replace("var q:", "replace(&mut bins)\n    var q:") + MUTATE,
            SHELF.replace("q = q + 1", "replace(&mut bins)\n        q = q + 1")
            + MUTATE,
            SHELF.replace(
                "var q:", "let alias = &mut bins\n    replace(alias)\n    var q:"
            )
            + MUTATE,
            SHELF.replace("zones: &mut", "other: &mut Array<Bin>, zones: &mut").replace(
                "bins[q]", "other[q]"
            ),
        ):
            with self.subTest(source=src):
                self.assertEqual(facts(src)[1], [])

    def test_scope_and_names(self):
        changed = CLOCK.replace(
            "var n:",
            "events[0] = Stamp { second: 99999, sequence: 999, original: 0 }\n    var n:",
        )
        self.assertEqual(len(facts(changed)[1]), 1)
        old = CLOCK.replace("events[n].sequence", "events[n].original")
        self.assertEqual(len(facts(old)[1]), 2)
        renamed = SHELF.replace("location", "other").replace("zone", "project")
        graph, result = facts(renamed)
        self.assertEqual(graph.ops[result[0].read].tag, "other")
        self.assertEqual(result[0].interval, (5, 24569))
