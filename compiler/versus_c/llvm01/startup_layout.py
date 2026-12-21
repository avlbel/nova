"""Generate three isolated compiler layouts from the identical pinned tree."""

from random import Random

BASE = "4bc11d0bf52614d21c7237f92e5f1f9948068643"
CACHES = ("warm", "fresh", "disabled")
MODES = ("stock", "alias", "split")
PAIRS = tuple(("stock", m) for m in MODES)
SEED = 201405
ROUNDS = 24


def variant(original, mode):
    tree = original.copy()
    src = tree["nova01.py"]
    if mode == "stock":
        return tree
    if mode == "alias":
        assert src.count("    sys.exit(main())") == 1
        tree["nova01.py"] = src.replace(
            "    sys.exit(main())",
            '    sys.modules["nova01"] = sys.modules[__name__]\n    sys.exit(main())',
        )
        return tree
    if mode != "split":
        raise ValueError(mode)
    body, mark, main = src.partition("def main():")
    assert mark and "compiler01.py" not in tree
    doc, body = body.split("\n", 1)
    for name in ("argparse", "json", "subprocess", "sys"):
        stmt = f"import {name}\n"
        assert body.count(stmt) == 1
        body = body.replace(stmt, "")
    tree["compiler01.py"] = (
        '"""Nova 0.1 checking and C11 generation shared by CLI and IR consumers."""\n'
        + body.rstrip()
        + "\n"
    )
    tree["nova01.py"] = (
        doc
        + """

import argparse
import json
from pathlib import Path
import subprocess
import sys

# Preserve Python imports used by tools and by older Nova clients.
from compiler01 import (
    Compiler, Error, Function, Node, Parser, Value, base, borrowed, ctype,
    deref, inner, owner, unique, Counter, Facts, FULL, analyze, arithmetic,
    batches, birth_plan, bounds, check_write, container_code, dataclass,
    intersect, payload_order, plan_store, pool_methods, prec, ranged, scalar,
    simple, stable, storage, store_methods, string_output, write_link,
)


"""
        + mark
        + main
    )
    for name, s in tree.items():
        if name.endswith(".py"):
            tree[name] = s.replace("from nova01 import ", "from compiler01 import ")
    return tree


def schedule(tasks, pairs, caches, rounds, seed):
    rng = Random(seed)
    keys = [(name, cache, a, b) for name in tasks for cache in caches for a, b in pairs]
    assert rounds % 2 == 0 and len(set(keys)) == len(keys)
    flips = {k: rng.sample([0, 1] * (rounds // 2), rounds) for k in keys}
    for i in range(rounds):
        for j, k in enumerate(rng.sample(keys, len(keys))):
            name, cache, a, b = k
            yield dict(
                case=name, cache=cache, a=a, b=b, round=i, position=j, flip=flips[k][i]
            )
