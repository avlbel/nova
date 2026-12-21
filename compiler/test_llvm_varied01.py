import unittest

from versus_c.llvm01 import varied_cases as v


class Varied(unittest.TestCase):
    def test_orders(self):
        for kind in v.KINDS:
            for n in (1, 2, 31, 128):
                for f in (1, 4, 7):
                    rows = list(v.inputs(kind, n, f))
                    self.assertEqual(len(rows), 3)
                    for label, x in rows:
                        y = v.model(kind, x)
                        k = (n - (kind == "adjacent")) * f // 8
                        self.assertEqual(y[0], k)
                        self.assertEqual(y[k + 1 :], x[k:])
                        if label == "prefix":
                            self.assertEqual(y[1:], x)
                    if kind != "adjacent":
                        self.assertEqual(sorted(rows[0][1]), sorted(rows[1][1]))

    def test_edges(self):
        for kind in v.KINDS:
            self.assertEqual(list(v.model(kind, [])), [0])
        x = [v.word(i, j) for i, j in enumerate([-10, -9, 19, 20])]
        self.assertEqual(list(v.model("interval", x)), [2, x[1], x[2], *x[2:]])
        x = [v.word(i, j) for i, j in enumerate([1, 1, 1, 0, 1, 1])]
        self.assertEqual(list(v.model("adjacent", x)), [2, x[2], x[3], *x[2:]])
        self.assertEqual(
            list(v.model("flags", [1, 256, 65536, 1 << 24])),
            [1, 256, 256, 65536, 1 << 24],
        )
