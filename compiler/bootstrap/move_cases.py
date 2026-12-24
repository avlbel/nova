"""Independent leaf enumeration for transfers of local arrays."""

from collections import Counter
from itertools import product

import flow_cases as flow

LEAVES = tuple(product((False, True), repeat=2))


def moved(name, pos, *sites):
    assert sites
    return (
        "E_MOVE",
        pos,
        "use after move: " + name,
        tuple(dict(role="move", pos=site, name=name) for site in sites),
    )


def label(tree, tail="take", test="flag", ty="i32", prefix=False):
    """Count complete paths through a tree. Every transfer is at a leaf."""
    lines = ["// σ🙂"] if prefix else []
    lines.extend([f"fn f(z:&{ty},a:&{ty},flag:bool)->&{ty}{{", f"let v=Array<{ty}>()"])
    sites = []
    exits = []

    def render(node):
        left, right = node
        if isinstance(left, bool):
            exits.append(right)
            if left:
                lines.append("let b=v")
                if not right:
                    sites.append(f"{len(lines)}:7")
            if right:
                lines.append("return z")
        else:
            lines.append("if " + test + "{")
            render(left)
            lines.append("}else{")
            render(right)
            lines.append("}")

    render(tree)
    row = len(lines) + 1
    wrong, other = ("true", "bool") if ty == "i32" else ("1", "i32")
    suffix = {
        "take": ("let t=v", "return a"),
        "push": (f"v.push({wrong})", "return a"),
        "ref": ("return &v[0]",),
        "param": ("return a",),
    }
    lines.extend(suffix[tail])
    lines.append("}")
    if all(exits):
        expected = "E_TYPE", f"{row}:1", "unreachable statement", ()
    elif tail != "param" and sites:
        column = {"take": 7, "push": 1, "ref": 9}[tail]
        expected = moved("v", f"{row}:{column}", *sites)
    elif tail == "push":
        expected = "E_TYPE", f"{row}:8", f"expected {ty}, got {other}", ()
    elif tail == "ref":
        expected = "E_ESCAPE", f"{row}:1", "reference escapes local storage", ()
    else:
        expected = "ok", ("a", "z") if any(exits) else ("a",)
    return ("\r\n" if prefix else "\n").join(lines), expected


def matrix():
    for left, right, tail, test, ty, prefix in product(
        LEAVES,
        LEAVES,
        ("take", "push", "ref", "param"),
        ("flag", "true", "false"),
        ("i32", "bool"),
        (False, True),
    ):
        yield "matrix", *label((left, right), tail, test, ty, prefix)


def nested():
    for a, b, c, d in product(LEAVES, repeat=4):
        for tree in (
            (((a, b), c), d),
            ((a, (b, c)), d),
            ((a, b), (c, d)),
            (a, ((b, c), d)),
            (a, (b, (c, d))),
        ):
            yield "nested", *label(tree)


def special():
    head = "fn f(z:&i32,a:&i32,flag:bool)->&i32{\nlet v=Array<i32>()\n"
    ok = ("ok", ("a",))
    for body, answer in (
        ("let q=v\nlet t=q\nlet s=v", moved("v", "5:7", "3:7")),
        ("let q=v\nlet t=q\nlet s=q", moved("q", "5:7", "4:7")),
        ("let q=v\nif flag{let r=q}\nq.push(true)", moved("q", "5:1", "4:15")),
        ("var q=v\nq.push(1)\nlet r=q", ok),
        ("let q=v\nq.push(1)", ("E_MUT", "4:1", "immutable destination", ())),
        ("let q=v\nif flag{let t=v}", moved("v", "4:15", "3:7")),
        ("if flag{let q=v}\nif flag{let r=v}", moved("v", "4:15", "3:15")),
        ("if flag{let q=v}\nlet q=Array<bool>()\nlet r=q", ok),
        (
            "let w=Array<i32>()\nif flag{let t=v}else{let t=w}\nlet k=w",
            moved("w", "5:7", "4:28"),
        ),
        ("if flag{let w=Array<i32>()\nlet t=w}\nlet w=Array<i32>()\nlet k=w", ok),
        (
            "if flag{let q=v\nif flag{return a}else{return z}}\nlet t=v",
            ("ok", ("a", "z")),
        ),
        ("if flag{let q=v\nif flag{return z}}\nlet t=v", moved("v", "5:7", "3:15")),
        ("if flag{let q=v\nreturn a}else{let q=v\nlet t=v}", moved("v", "5:7", "4:21")),
        (
            "if flag{let q=v\nreturn a}\nif flag{let q=v}\nlet t=v",
            moved("v", "6:7", "5:15"),
        ),
        ("if flag{let q=v\nlet t=v\nreturn a}else{let q=v}", moved("v", "4:7", "3:15")),
        ("v.push(1)\nlet q=v\nlet t=v", ("E_MUT", "3:1", "immutable destination", ())),
        ("let q=v\nlet t=v\nv.push(true)", moved("v", "4:7", "3:7")),
        ("let q=v\nreturn z\nlet t=v", ("E_TYPE", "5:1", "unreachable statement", ())),
        ("let q=v\nif flag{return z}\nlet t=v", moved("v", "5:7", "3:7")),
        ("let r=z\nlet q=v\nlet s=r", ok),
    ):
        yield "special", head + body + "\nreturn a}", answer
    for extra in (
        "let r=&v[0]\nlet q=v\nreturn r",
        "let r=&v[0]\nlet q=v\nreturn a",
        "let q=v\nlet r=&v[0]\nreturn r",
        "let q=v\nlet t=v\ng()\nreturn a",
        "let q=v\nlet t=v\nwhile flag{}\nreturn a",
        "let q=v\nlet t=v\nlet a=1\nreturn z",
        "let q=v\nif flag{let r=&v[0]}\nreturn a",
        "let q=v\nlet t=v\nreturn &mut v[0]",
    ):
        yield "outside", head + extra + "}", None


def directed():
    yield from (
        (g, text, reply)
        for g, text, reply in flow.directed()
        if g not in ("frozen", "moves")
    )
    for name, text, reply in flow.frozen():
        yield "manual", text, reply
    yield from (("move-" + g, text, reply) for g, text, reply in matrix())
    yield from nested()
    yield from special()


def expected():
    cases = list(directed())
    groups = Counter(group for group, _, _ in cases)
    assert groups["manual"] == 32
    for group, size in (("move-matrix", 768), ("nested", 1280)):
        assert groups[group] == len({s for g, s, _ in cases if g == group}) == size
    answers = Counter()
    sites = Counter()
    for group, text, answer in cases:
        if answer is None:
            flow.straight.origin.bind.v.Parser(text).parse()
            answers["outside"] += 1
        else:
            actual = flow.straight.full(text)
            assert actual == answer, (group, text, answer, actual)
            answers[answer[0]] += 1
            if answer[0] == "E_MOVE":
                sites[len(answer[3])] += 1
    print("cases", len(cases), dict(groups), flush=True)
    print("answers", dict(answers), "sites", dict(sorted(sites.items())), flush=True)
    return cases


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    expected()
