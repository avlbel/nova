"""Independently label source trees, without traversing B3 statement tables."""

from collections import Counter
from itertools import product
import json
from pathlib import Path

import precedence_cases as straight

HERE = Path(__file__).parent
LEAVES = ("", "z", "a", "&x", "&y")
MOVED = {
    "then-exit",
    "else-exit",
    "then-live",
    "else-live",
    "both-live",
    "then-live-only",
    "else-live-only",
    "both-exit",
    "literal-live",
}


def frozen():
    rows = (HERE / "branch-cases.jsonl").read_text().splitlines()
    assert len(rows) == 32
    for line in rows:
        row = json.loads(line)
        tag, *parts = row["expect"]
        if tag == "ok":
            expected = tag, tuple(parts[0])
        else:
            pos, message, related = parts
            expected = tag, pos, message, tuple(related)
        yield row["id"], row["source"], expected


def label(tree, tail, result="i32", comment=False):
    """Build the text. An empty leaf is a witness that the suffix is live."""
    other = "bool" if result == "i32" else "i32"
    lines = ["// σ🙂"] if comment else []
    lines.append(f"fn f(z:&{result},a:&{result},flag:bool,n:i32)->&{result}{{")
    start = f"{len(lines)}:1"
    values = {"i32": "1", "bool": "true"}
    lines.extend(["let x=" + values[result], "let y=" + values[other]])
    sources = set()
    errors = []

    def render(node, dead=False):
        if isinstance(node, tuple):
            test, left, right = node
            lines.append("if " + test + "{")
            if test == "n":
                errors.append(
                    ("E_TYPE", f"{len(lines)}:4", "expected bool, got i32", ())
                )
            render(left)
            lines.append("}else{")
            render(right)
            lines.append("}")
        elif node:
            lines.append("return " + node)
            row = len(lines)
            if dead:
                errors.append(("E_TYPE", f"{row}:1", "unreachable statement", ()))
            elif node == "&x":
                errors.append(
                    ("E_ESCAPE", f"{row}:1", "reference escapes local storage", ())
                )
            elif node == "&y":
                msg = f"expected &{result}, got &{other}"
                errors.append(("E_TYPE", f"{row}:8", msg, ()))
            else:
                sources.add(node)

    def leaves(node):
        if isinstance(node, tuple):
            yield from leaves(node[1])
            yield from leaves(node[2])
        else:
            yield node

    render(tree)
    open_path = "" in leaves(tree)
    render(tail, dead=not open_path)
    if open_path and not tail:
        errors.append(("E_TYPE", start, "missing return", ()))
    lines.append("}")
    text = ("\r\n" if comment else "\n").join(lines)
    return text, errors[0] if errors else ("ok", tuple(sorted(sources)))


def matrix():
    for result, comment, test in product(
        ("i32", "bool"), (False, True), ("true", "false", "flag", "n")
    ):
        for yes, no, tail in product(LEAVES, repeat=3):
            yield "matrix", *label((test, yes, no), tail, result, comment)


def nest():
    for a, b, c, d in product(LEAVES, repeat=4):
        for tree in (
            ("flag", ("true", ("false", a, b), c), d),
            ("flag", ("true", a, ("false", b, c)), d),
            ("flag", ("true", a, b), ("false", c, d)),
            ("flag", a, ("true", ("false", b, c), d)),
            ("flag", a, ("true", b, ("false", c, d))),
        ):
            yield "nest", *label(tree, "a")


def extra():
    ok = ("ok", ("a", "z"))
    head = "fn f(z:&i32,a:&i32,b:bool)->&i32{\n"
    for body, answer in (
        ("", ("E_TYPE", "1:1", "missing return", ())),
        ("if b{}else{}\nreturn a", ("ok", ("a",))),
        ("if true{}else{return z}\nreturn a", ok),
        ("if b{let q=a\nreturn q}\nlet q=z\nreturn q", ok),
        ("let n=true\nif n{return a}\nreturn z", ok),
        ("if 1{return a}\nreturn z", ("E_TYPE", "2:4", "expected bool, got i32", ())),
        ("if b{if true{}else{}}else{return a}\nreturn z", ok),
        ("if b{return a}\nif b{return z}\nreturn z", ok),
        (
            "if b{let x=Array<bool>()\nx.push(true)}\nreturn a",
            ("E_MUT", "3:1", "immutable destination", ()),
        ),
        ("if b{var x=Array<bool>()\nx.push(true)\nreturn z}\nreturn a", ok),
        (
            "let x=Array<i32>()\nif b{return z}else{return a}\nx.push(false)",
            ("E_TYPE", "4:1", "unreachable statement", ()),
        ),
        (
            "let x=Array<i32>()\nif b{return z}\nx.push(false)\nreturn a",
            ("E_TYPE", "4:8", "expected i32, got bool", ()),
        ),
        (
            "if b{return z}\nreturn a\nif b{}",
            ("E_TYPE", "4:1", "unreachable statement", ()),
        ),
    ):
        yield "extra", head + body + "\n}", answer

    for size in (1, 2, 8, 64):
        aliases = ["let q0=z", *(f"let q{i}=q{i - 1}" for i in range(1, size))]
        yield (
            "aliases",
            head + "\n".join(aliases + [f"if b{{return q{size - 1}}}", "return a}"]),
            ok,
        )
        names = [f"r{i}" for i in reversed(range(size))]
        args = ",".join(k + ":&i32" for k in names)
        body = "\n".join(f"if false{{return {k}}}" for k in names)
        src = f"fn f({args})->&i32{{\n{body}\nreturn r0}}"
        yield "sources", src, ("ok", tuple(sorted(names)))
    for stmt in (
        "let x=other",
        "g()",
        "let b=true",
        "var c:i32=1",
        "loop{break}",
        "return &mut b",
        "if a{return z}",
        "while b{}",
        "let x=b",
        "a=1",
    ):
        for first in (True, False):
            lines = [stmt, "if b{return &b}", "return z"]
            if not first:
                lines.reverse()
            yield "outside", head + "\n".join(lines) + "}", None


def directed():
    for key, text, answer in frozen():
        yield (
            "moves" if key in MOVED else "frozen",
            text,
            None if key in MOVED else answer,
        )
    for group, text, row in straight.directed():
        if row != straight.UNKNOWN:
            yield "previous", text, straight.reply(text, row)
    yield from matrix()
    yield from nest()
    yield from extra()


def expected():
    cases = list(directed())
    groups = Counter(group for group, _, _ in cases)
    assert groups["frozen"] == 23 and groups["moves"] == 9
    assert groups["previous"] == 1326
    for key, size in (("matrix", 2000), ("nest", 3125)):
        assert groups[key] == len({s for k, s, _ in cases if k == key}) == size
    answers = Counter()
    for group, text, answer in cases:
        if answer is None:
            straight.origin.bind.v.Parser(text).parse()
            answers["outside"] += 1
        else:
            actual = straight.full(text)
            assert actual == answer, (group, text, answer, actual)
            answers[answer[0]] += 1
    print("cases", len(cases), dict(groups), flush=True)
    print("answers", dict(answers), flush=True)
    return cases


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    expected()
