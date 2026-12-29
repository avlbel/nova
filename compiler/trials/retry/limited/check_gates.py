"""Small regressions for the combined decision, independent of actual measurements."""
from copy import deepcopy
from itertools import product
from unittest import TestCase, main
from unittest.mock import patch

import speed
from build_cost import CC, LEVELS, TASKS
from gates import verdict


class Gates(TestCase):
    def setUp(self):
        self.build = {"-".join(k): dict(build=True, size=True, always_lower=False)
                      for k in product(TASKS, CC, LEVELS)}
        self.rows = [dict(task=t, name=n, controls=0, rss=True, above=0, orders=1, above_half=0,
                          oversize=0) for t, n in product(TASKS, speed.ALL[3:])]

    def test_abi(self):
        class Issued(Exception):
            pass
        def issue(root, cc, name, raw):
            raise Issued
        # Exercise the actual guard before invoking any compiler.
        bench = speed.bench
        for arms in (bench.ARMS, speed.ALL):
            for task, name in product(TASKS, arms):
                key = (task, "gcc", 0, name)
                for nova in (True, False):
                    code = "/* example */\n" + speed.wrapper(task, nova)
                    expected = Issued if nova == (name not in ("inplace", "value")) else AssertionError
                    with self.subTest(key=key, nova=nova), patch.multiple(
                        bench, ARMS=arms, keys=lambda:[key], meter=lambda _:None,
                        check_sources=lambda:{key:bench.digest(code.encode())},
                        source=lambda *args:(code,{}), build=issue
                    ), self.assertRaises(expected):
                        bench.series(None, {}, {}, 1, speed.HOME)

    def test_build(self):
        self.assertEqual(verdict(self.build, self.rows), dict.fromkeys(LEVELS, True))
        for key in self.build:
            for field in ("build", "size"):
                build = deepcopy(self.build)
                build[key][field] = False
                self.assertEqual(verdict(build, self.rows),
                                 {k:not key.endswith("-"+k) for k in LEVELS})

    def test_runtime(self):
        for i, row in enumerate(self.rows):
            if row["name"] not in LEVELS:
                continue
            for field in ("controls","rss","above","above_half","oversize"):
                rows = deepcopy(self.rows)
                rows[i][field] = False if field == "rss" else 1
                self.assertEqual(verdict(self.build, rows), {k:k != row["name"] for k in LEVELS})
        for rows in (self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaises(AssertionError):
                verdict(self.build, rows)
        with self.assertRaises(AssertionError):
            verdict({}, self.rows)

    def test_cells(self):
        # The sample is synthetic. Include both compilers and both denominators.
        cells = [dict(task=t, cc=cc, name=n, base=a, ratio=1.10 if n != "inplace" else 1.05,
                      AB=1.09, BA=1.11, peak=32768, to_stock=.5, size=1.5)
                 for t, cc, n in product(TASKS, CC, speed.ALL)
                 for a in speed.ALL[:1 if n in speed.ALL[:2] else 2] for i in range(24)]
        valid = dict.fromkeys(TASKS, True)
        def result():
            return verdict(self.build, speed.classify(cells, valid))
        self.assertTrue(all(result().values()))
        for n, field, value in (("inplace","ratio",.949), ("inplace","ratio",1.051),
                                ("value","peak",32769), ("root","peak",0)):
            r = next(c for c in cells if c["name"] == n)
            old, r[field] = r[field], value
            self.assertFalse(any(result().values()))
            r[field] = old
        for base in speed.ALL[:2]:
            r = next(c for c in cells if c["name"] == "root" and c["base"] == base)
            for field, value in (("ratio",1.101), ("size",1.501), ("to_stock",.501)):
                old, r[field] = r[field], value
                self.assertEqual(result(), dict(root=False, direct=True))
                r[field] = old
        valid[TASKS[-1]] = False
        self.assertFalse(any(result().values()))


if __name__ == "__main__":
    main()
