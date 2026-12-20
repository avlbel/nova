"""Cross-check every accepted small tree against direct checked evaluation."""

from itertools import product
from operator import add, sub, mul, floordiv, mod
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Value
from syntax01 import Node
from versus_c.pipeline.partition import partition


TOP = (1 << 32) - 1
INTERVALS = ((0, 7), (1, 8), (65530, 65537), (TOP - 3, TOP))
OPS = {"+": add, "-": sub, "*": mul, "/": floordiv, "%": mod}


def check():
    env = {k: Value("usize", k) for k in ("x", "y")}
    trees = accepted = strict = cases = 0
    for a, b, order, side in product(OPS, OPS, ("xxy", "xyx", "yxx"), (0, 1)):
        leaves = [Node("", "id", (key,)) for key in order]
        inner = Node("", "binary", (a, *leaves[side : side + 2]))
        args = (inner, leaves[2]) if not side else (leaves[0], inner)
        root = Node("", "binary", (b, *args))
        for xs, ys in product(INTERVALS, repeat=2):
            domains = {"x": xs, "y": ys}
            # Give the analyzer no extra facts about the intermediate values.
            intervals = {id(v): domains[v.args[0]] for v in leaves}
            intervals[id(root)] = intervals[id(inner)] = (0, TOP)
            trees += 1
            proof = partition(root, intervals, env)
            if not proof:
                continue
            accepted += 1
            low, high = proof[-1]
            strict += (low, high) != (0, TOP)
            for x, y in product(range(xs[0], xs[1] + 1), range(ys[0], ys[1] + 1)):
                values = [x if key == "x" else y for key in order]
                # Apply Python's exact integer operators. Any zero divisor
                # or invalid intermediate in an accepted tree is a failure.
                u = OPS[a](*values[side : side + 2])
                v = OPS[b](u, values[2]) if not side else OPS[b](values[0], u)
                assert 0 <= u <= TOP and 0 <= low <= v <= high <= TOP, (root, x, y, proof)
                cases += 1
    assert 0 < strict <= accepted < trees
    print(dict(trees=trees, accepted=accepted, narrower_than_full=strict, evaluations=cases))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    check()
