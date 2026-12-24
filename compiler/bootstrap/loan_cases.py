"""Label straight-line borrows independently of declaration and token tables."""

from collections import Counter
from itertools import product

import move_cases as base


def conflict(pos, name, direct, origin, use):
    role = "borrow" if direct else "binding"
    return (
        "E_BORROW",
        pos,
        "overlapping access through " + name,
        (dict(role=role, pos=origin, name=name), dict(role="use", pos=use, name=name)),
    )


def matrix():
    for ty, init_s, init_t, order, reads, ending in product(
        ("i32", "bool"),
        ("r", "&v[1]", "&w[0]"),
        ("r", "s", "&w[0]"),
        ("v", "w", "vw", "wv"),
        ("", "r", "s", "t", "tsr", "rts", "tsts"),
        ("z", "r", "s", "t", ""),
    ):
        lines = [
            f"fn f(z:&{ty})->&{ty}{{",
            f"let v=Array<{ty}>()",
            f"let w=Array<{ty}>()",
            "let r=&v[0]",
            "let s=" + init_s,
            "let t=" + init_t,
        ]
        aliases = {"r": "&v[0]", "s": init_s, "t": init_t}
        owners = {}
        for name, expr in aliases.items():
            owners[name] = expr[1] if expr.startswith("&") else owners[expr]
        moves = {}
        for owner in order:
            lines.append("let b" + owner + "=" + owner)
            moves[owner] = f"{len(lines)}:8"
        uses = {}
        for i, name in enumerate(reads):
            lines.append(f"let c{i}={name}")
            uses.setdefault(name, f"{len(lines)}:8")
        if ending:
            lines.append("return " + ending)
            uses.setdefault(ending, f"{len(lines)}:8")
        text = "\n".join(lines) + "}"
        answer = ("ok", ("z",))
        if not ending:
            answer = ("E_TYPE", "1:1", "missing return", ())
        elif ending != "z":
            answer = (
                "E_ESCAPE",
                f"{len(lines)}:1",
                "reference escapes local storage",
                (),
            )
        for owner in order:
            found = False
            for line, (name, expr) in enumerate(aliases.items(), 4):
                if owner == owners[name] and name in uses:
                    answer = conflict(
                        moves[owner],
                        name,
                        expr.startswith("&"),
                        f"{line}:7",
                        uses[name],
                    )
                    found = True
                    break
            if found:
                break
        yield "matrix", text, answer


def special():
    head = "fn f(z:&i32)->&i32{\nlet v=Array<i32>()\n"
    ok = ("ok", ("z",))
    for body, answer in (
        ("let r=&v[0]\nlet a=r\nlet b=v\nreturn z", ok),
        ("let r=&v[0]\nlet b=v\nlet c=b\nreturn z", ok),
        ("let r=&v[0]\nvar b=v\nb.push(1)\nreturn z", ok),
        ("let r=&v[0]\nlet b=v\nlet c=v\nreturn z", base.moved("v", "5:7", "4:7")),
        ("let b=v\nlet r=&v[0]\nreturn r", base.moved("v", "4:8", "3:7")),
        (
            "let b=v\nlet r=&b[0]\nlet c=b\nreturn r",
            conflict("5:7", "r", True, "4:7", "6:8"),
        ),
        (
            "let r=&v[0]\nlet b=v\nlet c=v\nreturn r",
            conflict("4:7", "r", True, "3:7", "6:8"),
        ),
        (
            "let r=&v[0]\nlet b=v\nb.push(true)\nreturn r",
            conflict("4:7", "r", True, "3:7", "6:8"),
        ),
        (
            "let r=&v[0]\nv.push(1)\nlet b=v\nreturn r",
            ("E_MUT", "4:1", "immutable destination", ()),
        ),
        (
            "let r=&v[0]\nv.push(true)\nlet b=v\nreturn r",
            ("E_TYPE", "4:8", "expected i32, got bool", ()),
        ),
        (
            "let r=&v[0]\nlet x=r\nlet t=x\nlet b=v\nreturn t",
            conflict("6:7", "t", False, "5:7", "7:8"),
        ),
        (
            "let r=&v[0]\nlet a=r\nlet b=v\nlet c=a\nreturn r",
            conflict("5:7", "r", True, "3:7", "7:8"),
        ),
        ("let r=&v[0]\nlet b=v\nreturn z\nreturn r", None),
        ("let r=&v[0]\nif true{let b=v}\nreturn r", None),
        ("let r=&v[0]\nlet b=v\nreturn &mut b[0]", None),
        ("let r=&v[0]\nlet b=v\ng()\nreturn r", None),
    ):
        yield "special", head + body + "}", answer


def cases():
    rows = [*matrix(), *special()]
    assert len({text for _, text, _ in rows}) == len(rows) == 2536
    counts = Counter()
    for _, text, answer in rows:
        actual = base.flow.straight.full(text)
        if answer:
            assert actual == answer, (text, answer, actual)
            counts[answer[0]] += 1
        else:
            counts["outside"] += 1
    print("loans", len(rows), dict(sorted(counts.items())), flush=True)
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    cases()
