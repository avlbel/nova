import unittest

from ir01 import checked_graphs
from llvm_backend01 import backend
from versus_c.llvm01 import cursor, record_word, stage_cases


class StageTests(unittest.TestCase):
    def test_sites(self):
        for name, src in stage_cases.sources().items():
            with self.subTest(name=name):
                graphs = checked_graphs(src, library=True)
                count = sum(cursor.plan(g) is not None for g in graphs.values())
                self.assertEqual(
                    len(graphs),
                    {"mixed32": 32, "dense32": 32, "dense8": 8}.get(name, 1),
                )
                self.assertEqual(
                    count, {"dense8": 8, "dense32": 32, "refusal": 0}.get(name, 1)
                )
                ir = backend.lower(src, library=True)[0]
                self.assertEqual(record_word.lower(src, "llvm"), ir)
                self.assertEqual(record_word.lower(src, "word") == ir, not count)

    def test_future(self):
        rows = [(10, 1), (20, 1), (30, -2), (40, 5), (50, 5)]
        self.assertEqual(stage_cases.model("adjacent", 0, rows), [rows[1], rows[2]])
        self.assertEqual(stage_cases.model("dense32", 3, rows), rows[-2:])
