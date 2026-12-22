"""An independent oracle for use after removal across four possible loop exits."""

from collections import Counter
from itertools import product

import verify  # noqa: F401  Same compiler import path as scope_check.py.
from nova01 import Compiler, Error
from test_borrow_scope01 import ROW, SETUP


ACTIONS = ("return 0", "return r.id", "break", "continue", "", "let v = r.id")


def example(steps, head, before, after):
    left, right, third, fourth = steps
    cond = "r.id > 0" if head else "run"
    first = "let seen = r.id" if before else ""
    end = "r.id" if after else "1"
    return (
        ROW
        + "fn f(run: bool, x: bool, y: bool, z: bool) -> i32 {\n"
        + SETUP
        + f"""    let r = &a[0]
    while {cond} {{
        {first}
        a.remove(0)
        if x {{
            if y {{ {left} }} else {{ {right} }}
        }} else {{
            if z {{ {third} }} else {{ {fourth} }}
        }}
    }}
    return {end}
}}
"""
    )


def conflict(steps, head, before, after):
    # There is no intervening reassignment. A read is reachable directly, via
    # a break, or after a back edge (which may also leave via the condition).
    for action in steps:
        if action in ("return r.id", "let v = r.id"):
            return True
        if action == "break" and after:
            return True
        if action in ("", "continue") and (head or before or after):
            return True
    return False


def main():
    if not __debug__:
        raise SystemExit("keep assertions")
    totals = Counter()
    for steps in product(ACTIONS, repeat=4):
        for flags in product((False, True), repeat=3):
            text = example(steps, *flags)
            need = conflict(steps, *flags)
            try:
                Compiler(text).build(True)
            except Error as err:
                assert need and (err.code, err.pos) == ("E_BORROW", "8:9"), text
                origin, use = err.related
                assert origin == dict(role="borrow", pos="5:13", name="r")
                line, column = map(int, use["pos"].split(":"))
                assert text.splitlines()[line - 1][column - 1 :].startswith("r.id"), (
                    text
                )
                assert use["role"] in ("loop_use", "use") and use["name"] == "r"
                totals["rejected"] += 1
            else:
                assert not need, text
                totals["accepted"] += 1
    print(dict(totals))
    assert sum(totals.values()) == 10368


if __name__ == "__main__":
    main()
