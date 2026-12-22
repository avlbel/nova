"""Cross the eight independent leaves with balanced and skewed source trees."""

from collections import Counter
from itertools import product

import verify  # noqa: F401  Set up the compiler import path.
from nova01 import Compiler, Error


def program(actions, shape):
    flags = iter(f"c{i}" for i in range(7))
    params = ", ".join(f"c{i}: bool" for i in range(7))
    lines = ["fn f(a: Array<i32>, " + params + ") -> usize {"]
    sites = []

    def emit(items):
        if len(items) == 1:
            if items[0] != "keep":
                lines.append("let b = a")
                if items[0] == "move":
                    sites.append(dict(role="move", pos=f"{len(lines)}:9", name="a"))
                else:
                    lines.append("return b.len")
            return
        split = {"left": len(items) - 1, "right": 1, "even": len(items) // 2}[shape]
        lines.append("if " + next(flags) + " {")
        emit(items[:split])
        lines.append("} else {")
        emit(items[split:])
        lines.append("}")

    emit(actions)
    lines.extend(["return a.len", "}"])
    return "\n".join(lines), sites


def check(shape):
    totals = Counter()
    for actions in product(("move", "keep", "stop"), repeat=8):
        text, sites = program(actions, shape)
        try:
            Compiler(text).build(True)
        except Error as err:
            if sites:
                assert err.code == "E_MOVE" and list(err.related) == sites, text
            else:
                assert actions == ("stop",) * 8, text
                assert err.code == "E_TYPE" and err.message == "unreachable statement"
            totals[err.code] += 1
        else:
            assert not sites and "keep" in actions, text
            totals["ok"] += 1
    assert totals == {"ok": 255, "E_TYPE": 1, "E_MOVE": 6305}
    print(shape, dict(totals), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for shape in ("even", "left", "right"):
        check(shape)
