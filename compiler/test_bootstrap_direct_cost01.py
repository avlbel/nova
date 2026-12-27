"""Keep every previous source and compare to the measured extended-fields installation."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class DirectCost(TestCase):
    def test_schedule(self):
        script = """
import indexed_time as t
import record_host
from collections import Counter
s = t.direct()
assert s.control is record_host and s.previous == "record-cost"
texts = s.corpus()
assert len(texts) == len(set(texts.values())) == 146
assert list(texts.items())[:115] == list(t.profile_inputs().items())
assert list(texts)[slice(*s.groups["generator"])] == ["emit"]
assert list(texts)[slice(*s.groups["pathsModule"])] == ["refs_paths"]
assert [i for lo, hi in list(s.groups.values())[:-1] for i in range(lo, hi)] == list(range(146))
slots = Counter((order, name, key, i % 7)
                for i, (order, _, name, key) in enumerate(t.schedule(texts, s.rounds, s.seed)))
assert len(slots) == 2 * 146 * 49 and set(slots.values()) == {8}
assert sum(slots.values()) == 114464
"""
        sp.run([sys.executable, "-S", "-c", script], cwd=LIB, check=True, timeout=60)
