"""Two applications with distinct signed-field dependencies."""

from array import array
from random import Random

from versus_c.llvm01 import varied_cases as vc

KINDS = ("rollback", "overlap")


def record(x, y):
    return vc.word(x & 0xFFFFFFFF, y)


def model(kind, rows):
    pairs = [int(x).to_bytes(8, "little") for x in rows]
    start = 0 if kind == "rollback" else 4
    keep = [
        row
        for row, left, right in zip(rows, pairs, pairs[1:])
        if int.from_bytes(left[start : start + 4], "little", signed=True)
        > int.from_bytes(right[:4], "little", signed=True)
    ]
    return array("Q", [len(keep), *keep, *rows[len(keep) :]])


def boundaries():
    yield from vc.boundaries("adjacent")
    rng = Random(201473)
    fields = (vc.LOW, -1, 0, 1, vc.HIGH)
    for n in range(18):
        yield array(
            "Q", (record(rng.choice(fields), rng.choice(fields)) for _ in range(n))
        )
    for i in range(len(fields)):
        yield array("Q", (record(x, fields[(j + i) % 5]) for j, x in enumerate(fields)))


def inputs(kind, n, fraction):
    rng = Random(201473 + 8 * n + fraction)
    regular = [(i + 1) * fraction // 8 > i * fraction // 8 for i in range(n - 1)]
    random = regular.copy()
    rng.shuffle(random)
    for order, mask in (
        ("regular", regular),
        ("random", random),
        ("prefix", sorted(regular, reverse=True)),
    ):
        rows = array("Q")
        start = -n if kind == "overlap" else 0
        for i, keep in enumerate([*mask, False]):
            end = start + 2 if kind == "overlap" else i - n // 2
            rows.append(record(start, end))
            left = end if kind == "overlap" else start
            start = left + (-1 if keep else rng.randrange(2))
        out = model(kind, rows)
        want = [x for x, yes in zip(rows, mask) if yes]
        assert out[0] == len(want) == (n - 1) * fraction // 8
        assert list(out[1 : 1 + len(want)]) == want
        yield order, rows, out


def source(kind, mode):
    assert kind in KINDS
    return comparison(mode, "id" if kind == "rollback" else "stock", ">", "id")


def comparison(mode, lhs, op, rhs):
    text = vc.source("adjacent", mode)
    if mode in ("c", "skip", "cpp"):
        for i, j in (
            [("i-1", "i")]
            if mode == "cpp"
            else [("i", "i+1")] + ([("write", "write+1")] if mode == "skip" else [])
        ):
            old = f"p[{i}].f_stock!=p[{j}].f_stock"
            assert text.count(old) == 1
            text = text.replace(old, f"p[{i}].f_{lhs}{op}p[{j}].f_{rhs}")
        return text
    original = "item.stock != items[read + 1].stock"
    assert text.count(original) == 1
    return text.replace(original, f"item.{lhs} {op} items[read + 1].{rhs}")


def driver(kind):
    return checker("FIRST" if kind == "rollback" else "STOCK", ">", "FIRST")


def checker(left, op, right):
    text = vc.driver("adjacent").decode()
    for field in ("stock_g", "f_stock"):
        macro = f"#define STOCK(x) ((x).{field})"
        text = text.replace(
            macro, macro + "\n" + macro.replace("STOCK", "FIRST").replace("stock", "id")
        )
    return text.replace(
        "STOCK(source[i+1])!=STOCK(source[i])",
        f"{left}(source[i]){op}{right}(source[i+1])",
    ).encode()
