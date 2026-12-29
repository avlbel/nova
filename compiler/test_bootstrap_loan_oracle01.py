"""Cross-check B4 conflict locations independently of the installed kits."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LoanOrderOracle(TestCase):
    def test_positions(self):
        script = r"""
from hashlib import sha256
import json

from loan_order_oracle import X, Piece, call, cases, conflicts, index, join, length, program, reference

digests = [sha256() for _ in range(3)]
seen = set()
for group, expr in cases():
    raw, a, b, _, _ = reference(group, expr)
    assert raw not in seen
    seen.add(raw)
    for digest, data in zip(digests, (raw, a, b), strict=True):
        digest.update(sha256(data).digest())
assert len(seen) == 597
assert [d.hexdigest() for d in digests] == [
    "d7c62591e09b627da4111f4a2cc192c36888fa1d7d05eeb56a4ed94733c1c819",
    "7220ee96121069d649e45d335cda74490935ae0439064ea4a7337263dde61dc4",
    "3b02695c98702c494c441f3e704883aa2895d639715f578c90839af462ca46e2",
]

# Mutate only the model. The same source still conflicts at the inner '('.
expr = program(join("return ", call(X, True, index(X, length(X, 1)))))
raw, a, b, _, total = reference("probe", expr)
assert total == 2
assert json.loads(a)["span"] == [raw.index(b"buffer["), raw.index(b"buffer[") + 6]
assert json.loads(b)["span"] == [raw.index(b"(buffer).len"), raw.index(b"(buffer).len") + 1]
grant, hold, inner, release, outer, end = expr.events
name, op, site, ident = inner
assert ident == site + 1
for first, left, right, count in (
    (grant, outer, inner, 2),  # read base before index
    (grant, (name, op, ident, ident), outer, 2),  # point at id inside parentheses
    ((X, "share", *grant[2:]), inner, outer, 0),  # forget exclusivity
):
    mutant = Piece(expr.text, (first, hold, left, release, right, end))
    assert len(conflicts(mutant)) == count
    try:
        reference("probe", mutant)
    except AssertionError:
        continue
    raise AssertionError("incorrect model passed")
"""
        result = sp.run([sys.executable, "-BS", "-c", script], cwd=LIB,
                        capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
