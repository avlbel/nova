"""Preserve all previous cost inputs, adding four profiles and the generator."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class RecordCost(TestCase):
    def test_schedule(self):
        script = """
import indexed_time as t
from collections import Counter
s = t.profiles()
texts = s.corpus()
assert len(texts) == len(set(texts.values())) == 115
assert list(texts.items())[:79] == list(t.result_inputs().items())
assert list(texts)[slice(*s.groups["generator"])] == ["emit"]
assert [i for lo, hi in list(s.groups.values())[:-1] for i in range(lo, hi)] == list(range(115))
slots = Counter((order, name, key, i % 7)
                for i, (order, _, name, key) in enumerate(t.schedule(texts, s.rounds, s.seed)))
assert len(slots) == 2 * 115 * 49 and set(slots.values()) == {8}
assert sum(slots.values()) == 90160
"""
        sp.run([sys.executable, "-S", "-c", script], cwd=LIB, check=True, timeout=60)
