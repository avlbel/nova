"""Programs without a result type. Label each execution before consulting Compiler."""

from itertools import product
import random

import move_cases as moves
import profile_check

full = moves.flow.straight.full
tokens = moves.flow.straight.tokens
OK = ("ok", ())


def paired():
    _, pairs = profile_check.prepare()
    for pair in pairs:
        for key in ("good", "bad"):
            text = pair[key]
            if pair["code"] == "E_ESCAPE":
                yield "references", text, None
            else:
                answer = OK
                if key == "bad":
                    answer = ("E_MOVE", pair["pos"], "use after move: a", tuple(pair["related"]))
                yield "pairs", text, answer


def label(tree, atom="i32", reverse=False, test="flag", declaration="let"):
    params = ["flag:bool", f"a:&mut Array<{atom}>", f"b:&Array<{atom}>"]
    if reverse:
        params.reverse()
    lines = ["fn f(" + ",".join(params) + "){", f"let c=Array<{atom}>()"]
    errors = {}
    uses = {}
    # Every current path has its own mapping of moved names to occurrences.
    # A return removes a path. Empty mappings are valid paths.
    def visit(items, states):
        for item in items:
            row = len(lines) + 1
            if not states:
                errors[row] = ("E_TYPE", f"{row}:1", "unreachable statement", ())
            if isinstance(item, tuple):
                yes, no = item
                lines.append(f"if {test}{{")
                left = visit(yes, states)
                lines.append("}else{")
                right = visit(no, states)
                lines.append("}")
                states = left + right
            elif item == "R":
                lines.append("return")
                states = []
            else:
                prefix = f"{declaration} x{row}="
                lines.append(prefix + item)
                uses[row] = f"{row}:{len(prefix)+1}"
                if item != "b":
                    prior = sorted({s[item] for s in states if item in s})
                    if prior:
                        errors[row] = moves.moved(item, uses[row], *(uses[i] for i in prior))
                    states = [{**s, item: row} for s in states]
        return states

    visit(tree, [{}])
    text = "\n".join([*lines, "}"])
    if not uses:
        return text, None
    return text, errors[min(errors)] if errors else OK


def matrix():
    arms = ("", "a", "b", "c", "R", "ac", "ca", "aR", "cR", "Ra", "cc", "aa", "bb")
    for left, right, tail in product(arms, arms, ("", "a", "b", "c", "ca", "aR", "Ra")):
        for i in range(3):
            text, answer = label(
                [(left, right), *tail],
                ("i32", "bool", "i32")[i],
                i == 1,
                ("flag", "true", "false")[i],
                "var" if i == 2 else "let",
            )
            yield "fork", text, answer
    for a, b, c in product(arms[:9], repeat=3):
        yield "nested", *label([([(a, b)], c), "a", "b", "c"])
        yield "successive", *label([(a, b), (c, "a"), "c"])


def extra():
    head = "fn f(a:&mut Array<i32>,b:&Array<bool>,flag:bool){\n"
    for body in (
        "let x=a\nlet y=x\nlet z=y",
        "let x=a\nlet y=x\nlet z=x",
        "let x=b\nlet y=x\nlet z=x",
        "let x=b\nlet y=a\nlet z=x\nlet w=y",
        "if flag{let x=a\nreturn}\nlet x=a",
        "if flag{let x=a}else{let x=b}\nlet y=a",
        "if false{let x=a}else{let x=a}\nlet x=a",
        "if flag{let x=a\nreturn\nlet y=a}\nlet q=a",
        "let x=a\nreturn\nlet y=a",
        "if flag{let x=(a)}\nlet y=a",
        "let x=a\nif flag{let y=a}\nreturn",
        "var x=Array<bool>()\nvar y=x\nlet z=x",
    ):
        text = head + body + "}"
        yield "extra", text, full(text)
    for body in (
        "", "return", "let x=Array<bool>()", "let x=a\nreturn x",
        "let x=a\nlet r=&x[0]", "let x=a\nwhile flag{}", "let x=a\nx.push(1)",
        "let x=a\nlet a=b", "let x=a\nlet y=a\nother()", "let x=a\nlet w:i32=1",
        "let x=a\nif 1{return}", "let x=a\nlet q=&mut x",
        "let x=a\nlet y=flag", "let x=a\nlet x=b",
    ):
        yield "outside", head + body + "}", None
    for text in (
        "fn f(a:&i32){let x=a}",
        "fn f(a:&mut Array<i32>)->i32{let x=a\nreturn 1}",
        "fn f(a:&Array<u8>){let x=a}",
        "fn f(a:&Array<i32>){let x=a}\nfn g(){}",
        "fn f(){let x=Array<usize>()\nlet y=x}",
    ):
        yield "outside", text, None


def histories(count, seed):
    rng = random.Random(seed)
    seen = set()
    for _ in range(count):
        forks = 6

        def block(depth):
            nonlocal forks
            items = []
            for _ in range(rng.randrange(1, 5)):
                if depth and forks and rng.randrange(3) == 0:
                    forks -= 1
                    items.append((block(depth - 1), block(depth - 1)))
                else:
                    items.append(rng.choice("aabbccRR"))
            return items

        text, answer = label(
            [(block(3), block(2)), *block(2)],
            rng.choice(("i32", "bool")), rng.choice((True, False)),
            rng.choice(("flag", "true", "false")), rng.choice(("let", "var")),
        )
        if text not in seen:
            seen.add(text)
            yield "histories", text, answer
