"""An adjacent signed rise, including ties and decreases among skipped rows."""

from array import array
from random import Random

from versus_c.llvm01 import varied_cases as vc


def model(rows):
    # Compare as signed i32 via a monotone bias, separate from the generator.
    keys = [(x >> 32) ^ (1 << 31) for x in rows]
    selected = [x for x, a, b in zip(rows, keys, keys[1:]) if a < b]
    return array("Q", [len(selected), *selected, *rows[len(selected) :]])


def inputs(n, fraction):
    assert 0 < n <= 131071 and fraction in (1, 4, 7)
    regular = [((i + 1) * fraction // 8) != (i * fraction // 8) for i in range(n - 1)]
    random = regular.copy()
    Random(201462 + 8 * n + fraction).shuffle(random)
    for label, mask in (
        ("random", random),
        ("prefix", sorted(regular, reverse=True)),
        ("regular", regular),
    ):
        # Maximum absolute value is bounded by the sequence length.
        stock = -1
        rows = array("Q", [vc.word(0, stock)])
        tie = False
        for i, yes in enumerate(mask, 1):
            if yes:
                stock += 1
            else:
                tie = not tie
                stock -= int(not tie)
            rows.append(vc.word(i, stock))
        out = model(rows)
        expected = [i for i, yes in enumerate(mask) if yes]
        assert out[0] == len(expected) == (n - 1) * fraction // 8
        assert [x & 0xFFFFFFFF for x in out[1 : 1 + len(expected)]] == expected
        yield label, rows, out


def source(mode):
    text = vc.source("adjacent", mode)
    first, second = {
        "c": ("p[i].f_stock", "p[i+1].f_stock"),
        "skip": ("p[i].f_stock", "p[i+1].f_stock"),
        "cpp": ("p[i-1].f_stock", "p[i].f_stock"),
    }.get(mode, ("item.stock", "items[read + 1].stock"))
    op = "!=" if mode in ("c", "skip", "cpp") else " != "
    old = first + op + second
    assert text.count(old) == 1
    text = text.replace(old, first + " < " + second)
    if mode == "skip":
        old = old.replace("[i]", "[write]").replace("i+1", "write+1")
        assert text.count(old) == 1
        text = text.replace(old, old.replace("!=", " < "))
    return text


def driver():
    text = vc.driver("adjacent")
    old = b"STOCK(source[i+1])!=STOCK(source[i])"
    assert text.count(old) == 1
    return text.replace(old, old.replace(b"!=", b">"))
