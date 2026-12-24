"""Compare decoder variants on the same B3 rows, including single corruptions."""

from collections import Counter
from pathlib import Path
import struct
import tempfile

import stream_time as stream
import tree_compare as tc
import tree_host

SOURCE = """fn first(x:i32) {
    var a:Array<i32>=Array<i32>()
    a[1] = send(2 - x, &mut a, "σ🙂")
    let rec = Outer { tag: Inner { key: x }, value: none }
    if let t = rec.tag { return t } else { return }
}
fn second() { return -7 }
"""
NODE = struct.Struct("=5Q")
STMT = struct.Struct("=8Q")
MAX = (1 << 64) - 1


def changes(rows, columns):
    for i, row in enumerate(rows):
        for j in columns:
            x = row[j]
            for y in sorted({0, 1, 2, x - 1, x + 1, MAX} - {x, -1, MAX + 1}):
                changed = (*row[:j], y, *row[j + 1 :])
                yield (i, j, y), [*rows[:i], changed, *rows[i + 1 :]]


def pack(nodes):
    return b"".join(NODE.pack(*row) for row in nodes)


def mutations(stmts, data):
    nodes = list(NODE.iter_unpack(data))
    for where, changed in changes(nodes, range(5)):
        yield "node", where, stmts, pack(changed)
    for where, changed in changes(stmts, (4, 5)):
        yield "end", where, changed, data
    for i in range(len(data)):
        yield "cut", i, stmts, data[:i]
    for i in range(1, NODE.size + 1):
        yield "extra", i, stmts, data + bytes(i)


def controls(observe, original, stmts, data):
    # The unmodified decoder must expose both changes to our comparison.
    rows = list(NODE.iter_unpack(data))
    binary = next(i for i, node in enumerate(rows) if node[0] == 12)
    rows[binary - 2], rows[binary - 1] = rows[binary - 1], rows[binary - 2]
    swapped = observe("base", stmts, pack(rows))
    assert swapped[0] == "ok" and swapped != original
    i = next(i for i, stmt in enumerate(stmts) if stmt[5])
    changed = list(stmts)
    row = changed[i]
    changed[i] = (*row[:4], row[5], row[4], *row[6:])
    assert observe("base", changed, data)[0] == "error"


def audit(mods, reply, empty):
    step, items, h, _, s, data, literals = reply
    assert step[0] == 0
    heads = list(struct.iter_unpack("=6Q", h))
    stmts = list(STMT.iter_unpack(s))

    def observe(key, statements, packed):
        try:
            nodes = (
                packed if key in ("stream", "both", "installed") else list(NODE.iter_unpack(packed))
            )
            result = mods[key].restore(
                items, heads, statements, nodes, literals.__getitem__
            )
        except (
            AssertionError,
            KeyError,
            IndexError,
            ValueError,
            struct.error,
        ) as error:
            return "error", type(error).__name__
        return "ok", result

    original = observe("base", stmts, data)
    assert original[0] == "ok"
    for key in mods:
        assert observe(key, stmts, data) == original
    if empty:
        assert not data
    else:
        kinds = {row[0] for row in NODE.iter_unpack(data)}
        assert kinds == set(range(1, len(mods["base"].OPS)))
        controls(observe, original, stmts, data)
    totals = Counter()
    for group, where, statements, packed in mutations(stmts, data):
        expected = observe("base", statements, packed)
        for key in ("direct", "stream", "both", "installed"):
            assert observe(key, statements, packed) == expected, (group, where, key)
        if expected[0] == "error":
            outcome = "rejected"
        else:
            assert group not in ("cut", "extra"), (group, where)
            field = (
                ("kind", "at", "data", "count", "label")[where[1]]
                if group == "node"
                else "end"
            )
            outcome = "unchanged" if expected == original else "different-" + field
        totals[group, outcome] += 1
    return totals


def check(root):
    mods = {**stream.t.variants(root), **stream.variants(root)}
    mods["installed"] = stream.t.load(stream.t.HERE / "materialize.py")
    first = {}
    for cc in ("gcc", "clang"):
        folder = root / cc
        tree_host.build(folder, cc)
        adapter = tc.installed_adapter(folder)
        for name, text in (("body", SOURCE), ("empty", "fn empty(){return}")):
            reference = tc.result(tc.v.Parser, text)
            assert reference[0] == "ok" and tc.result(adapter.Parser, text) == reference
            reply = adapter._native.parse(text)
            counts = audit(mods, reply, name == "empty")
            assert first.setdefault(name, (reply, counts)) == (reply, counts)
            print(cc, name, sum(counts.values()))
            for (group, outcome), n in sorted(counts.items()):
                print(group, outcome, n)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
