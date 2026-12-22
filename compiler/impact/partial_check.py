"""Cross the partial report with known dependency graphs and two real completions."""

from itertools import combinations, product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compiler01 import Compiler, Error
import partial01

NAMES = ("left", "middle", "low", "end")
EDGES = tuple(combinations(NAMES, 2))
ORDERS = (NAMES, NAMES[::-1], NAMES[2:] + NAMES[:2], NAMES[1::2] + NAMES[::2])


def build(edges, missing, order):
    bodies = {}
    for i, name in enumerate(NAMES):
        calls = [f"{target}(n)" for a, target in edges if a == name]
        if name in missing:
            calls.append(f"external{i}(n)")
        parts = calls or ["n"]
        bodies[name] = (
            f"fn {name}(n:usize)->usize {{ return " + " + ".join(parts) + " }\n"
        )
    return "".join(bodies[k] for k in order)


def oracle(edges, missing):
    # The source graph was generated in topological order. No AST required.
    distance = {}
    for name in reversed(NAMES):
        if name in missing:
            distance[name] = 1
        else:
            paths = [distance[t] + 1 for a, t in edges if a == name and t in distance]
            if paths:
                distance[name] = min(paths)
    return distance


def check(edges, missing, order):
    expected = oracle(edges, missing)
    source = build(edges, missing, order)
    try:
        comp = Compiler(source)
        comp.build(True)
    except Error as original:
        assert original.code == "E_UNKNOWN"
        result = partial01.recover(source, original)
    else:
        assert not missing
        result = partial01.report(source, comp.info, {})
    assert result and result["unknown"].keys() == expected.keys()
    assert result["checked"].keys() == set(NAMES) - expected.keys()
    for name, row in result["unknown"].items():
        target = row["callee"]
        line, col = map(int, row["site"].split(":"))
        text = source.splitlines()[line - 1]
        assert text.startswith("fn " + name + "(") and text[col - 1 :].startswith(
            target + "("
        )
        assert row["unknown_effects"] is True
        if name in missing:
            assert (
                row["reason"] == "missing" and target == f"external{NAMES.index(name)}"
            )
        else:
            assert row["reason"] == "dependency" and (name, target) in edges
            assert expected[name] == expected[target] + 1
    for expr in ("n", "n+1"):
        completed = source + "".join(
            f"fn external{i}(n:usize)->usize {{ return {expr} }}\n"
            for i in range(len(NAMES))
        )
        full = Compiler(completed)
        full.build(True)
        for k, r in result["checked"].items():
            assert full.info[k] == r
    for name in NAMES:
        subset = partial01.focus(result, name)
        assert subset["focus"] == name and subset["status"] == result["status"]
        assert subset["sha256"] == result["sha256"]
        if name in expected:
            assert not subset["checked"] and len(subset["unknown"]) == expected[name]
            current = name
            for _ in range(expected[name]):
                edge = subset["unknown"][current]
                assert edge == result["unknown"][current]
                current = edge["callee"]
            assert current not in NAMES
        else:
            assert not subset["unknown"] and subset["checked"] == {
                name: result["checked"][name]
            }
    assert partial01.focus(result, "absent") is None
    return len(expected)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    cases = unknown = partial = 0
    for bits, mask, order in product(
        range(1 << len(EDGES)), range(1 << len(NAMES)), ORDERS
    ):
        edges = [e for i, e in enumerate(EDGES) if bits & (1 << i)]
        missing = {n for i, n in enumerate(NAMES) if mask & (1 << i)}
        unknown += check(edges, missing, order)
        cases += 1
        partial += bool(missing)
    print(
        "graphs",
        cases,
        "partial",
        partial,
        "unknown",
        unknown,
        "checked",
        len(NAMES) * cases - unknown,
    )
