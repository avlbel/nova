"""Independent labels for first errors on a bounded set of reference returns."""

from collections import Counter
from itertools import product

import origin_check as origin
from subset import Compiler, Error

OUTSIDE, OK, ARG_TYPE, IMMUTABLE, REF_TYPE, ESCAPE, LIMIT = 0, 1, 2, 3, 4, 5, 9
I32, BOOL = 1, 2
NAMES = {I32: "i32", BOOL: "bool"}
VALUE = {I32: "1", BOOL: "true"}
UNKNOWN = (OUTSIDE, 0, 0, 0)


def tokens(text):
    return [word for word, _ in origin.bind.v.Parser(text).items]


def reply(text, answer):
    """Expand a compact answer into the observable part of Compiler.build."""
    tag, at, want, got = answer
    items = origin.bind.v.Parser(text).items
    assert 0 <= at < len(items)
    word, pos = items[at]
    if tag in (REF_TYPE, ARG_TYPE):
        assert want != got
        prefix = "&" if tag == REF_TYPE else ""
        msg = f"expected {prefix}{NAMES[want]}, got {prefix}{NAMES[got]}"
        return "E_TYPE", pos, msg, ()
    assert want == got == 0
    if tag == OK:
        return "ok", (word,)
    if tag == IMMUTABLE:
        return "E_MUT", pos, "immutable destination", ()
    assert tag == ESCAPE and word == "return"
    return "E_ESCAPE", pos, "reference escapes local storage", ()


def full(text):
    try:
        comp = Compiler(text)
        comp.build(library=True)
    except Error as err:
        return err.code, err.pos, err.message, tuple(err.related)
    (fn,) = comp.info.values()
    return "ok", tuple(fn["returns_ref_from"])


def matrix(*, mut_first=False):
    for result, param, element, decl, x, y, local, alias, comment in product(
        NAMES,
        NAMES,
        NAMES,
        ("var", "let"),
        (0, I32, BOOL),
        (0, I32, BOOL),
        (False, True),
        (False, True),
        (False, True),
    ):
        lines = [
            f"fn f(p:&{NAMES[param]})->&{NAMES[result]}{{",
            f"{decl} a=Array<{NAMES[element]}>()",
        ]
        error = None
        for i, val in enumerate((x, y)):
            if val:
                # The two positions have different literal spellings.
                literal = ("2" if val == I32 else "false") if i else VALUE[val]
                lines.append(f"a.push({literal})")
                if error is None:
                    if val != element and not (mut_first and decl == "let"):
                        error = ARG_TYPE, literal, element, val
                    elif decl == "let":
                        error = IMMUTABLE, "push", 0, 0
        ref = "&a[0]" if local else "p"
        if alias:
            lines.append("let r=" + ref)
            ref = "r"
        lines.append("return " + ref + "}")
        text = ("// σ🙂\r\n" if comment else "") + "\n".join(lines)
        ts = tokens(text)
        if error is not None:
            code, word, want, got = error
            at = ts.index(word) - (2 if code == IMMUTABLE else 0)
            answer = code, at, want, got
        elif (actual := element if local else param) != result:
            answer = REF_TYPE, ts.index("return") + 1, result, actual
        elif local:
            answer = ESCAPE, ts.index("return"), 0, 0
        else:
            answer = OK, ts.index("p"), 0, 0
        yield "matrix", text, answer


def ordered():
    for first, second, swap, local in product(
        ("var", "let"), ("var", "let"), (False, True), (False, True)
    ):
        lines = [
            "fn f(p:&i32)->&i32{",
            first + " a=Array<i32>()",
            second + " b=Array<bool>()",
        ]
        pushes = ["a.push(1)", "b.push(2)"]
        lines += pushes[::-1] if swap else pushes
        lines.append("return " + ("&a[0]" if local else "p") + "}")
        text = "\n".join(lines)
        ts = tokens(text)
        if first == "let" and not swap:
            answer = IMMUTABLE, ts.index("push") - 2, 0, 0
        else:
            answer = ARG_TYPE, ts.index("2"), BOOL, I32
        yield "order", text, answer


def directed():
    yield from matrix()
    yield from ordered()
    for group, text, (kind, name, at) in origin.expected():
        if group == "outside":
            if text == "fn f(p:&bool)->&i32{return p}":
                yield (
                    "mismatch",
                    text,
                    (REF_TYPE, tokens(text).index("return") + 1, I32, BOOL),
                )
            else:
                yield "outside", text, UNKNOWN
        elif kind == 1:
            yield group, text, (OK, name, 0, 0)
        else:
            yield group, text, (ESCAPE, at, 0, 0)
    for decl, extra, result, text in origin.priority():
        ts = tokens(text)
        if decl == "let":
            answer = IMMUTABLE, ts.index("push") - 2, 0, 0
        elif result == "p":
            answer = OK, ts.index("p"), 0, 0
        else:
            answer = ESCAPE, ts.index("return"), 0, 0
        yield "priority", text, answer
    for literal in ("0", "2147483647", "2147483648", "0" * 100, "0" * 101):
        text = "fn f()->&i32{let x=" + literal + "\nreturn &x}"
        known = len(literal) <= 100 and int(literal) < 2**31
        yield (
            "bounds",
            text,
            (ESCAPE, tokens(text).index("return"), 0, 0) if known else UNKNOWN,
        )
    for index in ("0", str(2**64 - 1), str(2**64)):
        text = "fn f(p:&Array<bool>)->&bool{return &p[" + index + "]}"
        yield (
            "bounds",
            text,
            (OK, tokens(text).index("p"), 0, 0) if int(index) < 2**64 else UNKNOWN,
        )
    for stmt in (
        "let b:i32=1",
        "g()",
        "if true{return p}",
        "let q=missing",
        "let p=1",
        "a[0]=1",
    ):
        for reverse in (False, True):
            body = [stmt, "a.push(true)"]
            lines = [
                "fn f(p:&i32)->&i32{let a=Array<i32>()",
                *(body[::-1] if reverse else body),
                "return p}",
            ]
            yield "outside", "\n".join(lines), UNKNOWN


def expected():
    cases = list(directed())
    assert len({text for group, text, _ in cases if group == "matrix"}) == 1152
    assert len(cases) == 1357
    alternatives = {text: r for _, text, r in matrix(mut_first=True)}
    wrong = 0
    groups = Counter()
    for group, text, answer in cases:
        groups[group] += 1
        if answer == UNKNOWN:
            origin.bind.v.Parser(text).parse()
            continue
        observed = full(text)
        assert observed == reply(text, answer), (text, answer, observed)
        if group == "matrix":
            wrong += answer != alternatives[text]
    print("cases", len(cases), dict(groups), flush=True)
    print("mutability first would change", wrong, "of", len(alternatives), flush=True)
    return cases


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    expected()
