"""Independent labels for the B4 return-origin observer. No admission changes."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import tempfile

import bind_check as bind
import names_check
from subset import Compiler, Error

HERE = Path(__file__).parent


def program():
    return bind.program() + (HERE / "origin.nova").read_text()


def labeled():
    for line in (HERE / "profile-pairs.jsonl").read_text().splitlines():
        p = json.loads(line)
        if p["code"] == "E_ESCAPE":
            yield "pair", p["good"], "p", 1
            yield "pair", p["bad"], "a" if p["family"] == "element" else "x", 2
    for atom, array, order, length, choice in product(
        ("i32", "bool"), (False, True), ("pq", "qp"), (0, 1, 2, 8, 64), "pql"
    ):
        val = "1" if atom == "i32" else "false"
        ty = f"Array<{atom}>" if array else atom
        params = ",".join(f"{key}:&{ty}" for key in order)
        init = f"var l={ty}()\nl.push({val})" if array else f"let l={val}"
        ref = f"&{choice}[0]" if array else "&l" if choice == "l" else choice
        body = [init]
        for i in range(length):
            body.append(f"let ref{i}={ref}")
            ref = f"ref{i}"
        body.append("return " + ref)
        code = f"fn f({params})->&{atom}{{" + "\n".join(body) + "}"
        yield "chain", code, choice, 2 if choice == "l" else 1


def outside():
    yield ""
    yield "fn f(){}"
    yield "fn f()->i32{return 1}"
    yield "fn f(a:&mut i32)->&mut i32{return a}"
    yield "fn f(p:&bool)->&i32{return p}"
    yield "fn f(p:&i32)->&i32{return p}\nfn g(){}"
    for body in (
        "return",
        "return missing",
        "return g(p)",
        "return &mut p",
        "if true {return p}\nreturn p",
        "let p=1\nreturn &p",
        "let q=missing\nreturn q",
        "var q=p\nq=p\nreturn q",
        "let x=1\nreturn x",
        "return p\nreturn p",
    ):
        yield "fn f(p:&i32)->&i32{" + body + "}"
    yield "fn f(p:&Array<i32>,i:usize)->&i32{return &p[i]}"


def priority():
    for decl, extra, result in product(("var", "let"), (False, True), ("r", "p")):
        lines = [
            "fn f(p:&i32)->&i32{",
            decl + " a=Array<i32>()",
            "a.push(1)",
            "let r=&a[0]",
        ]
        if extra:
            lines.append("a.push(2)")
        lines.append("return " + result + "}")
        yield decl, extra, result, "\n".join(lines)


def check_priority():
    for decl, extra, result, text in priority():
        items = bind.v.Parser(text).items
        tokens = [token for token, _ in items]
        at = tokens.index("return")
        local = result == "r"
        compiler = Compiler(text)
        try:
            compiler.build(library=True)
        except Error as err:
            if decl == "let":
                assert (err.code, err.pos) == ("E_MUT", "3:1"), text
            else:
                assert local and (err.code, err.pos) == ("E_ESCAPE", items[at][1]), text
            answer = (err.code, err.pos)
        else:
            assert not local and decl == "var"
            assert compiler.info["f"]["returns_ref_from"] == ["p"]
            answer = ("ok", "-")
        print(decl, "pushes", 1 + extra, "return", result, *answer)
        root = "a" if local else "p"
        yield "priority", text, (2 if local else 1, tokens.index(root), at)


def expected():
    for group, text, name, kind in labeled():
        items = bind.v.Parser(text).items
        tokens = [t for t, _ in items]
        at = tokens.index("return")
        index = tokens.index(name)
        compiler = Compiler(text)
        try:
            compiler.build(library=True)
        except Error as error:
            assert kind == 2 and (error.code, error.pos) == (
                "E_ESCAPE",
                items[at][1],
            ), (text, error)
        else:
            assert kind == 1 and compiler.info["f"]["returns_ref_from"] == [name], text
        yield group, text, (kind, index, at)
    for text in outside():
        bind.v.Parser(text).parse()
        yield "outside", text, (0, 0, 0)


def run(oracle, sanitize):
    wanted = list(expected()) + list(check_priority())
    assert Counter(group for group, _, _ in wanted) == {
        "pair": 24,
        "chain": 120,
        "outside": 17,
        "priority": 8,
    }
    print("python", len(wanted), "cases", flush=True)
    if oracle:
        return
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), False, sanitize, program, "origin_probe.c"
        )
        batch = []
        answers = []
        for group, text, result in wanted:
            size = len(bind.v.Parser(text).items)
            batch.append((text, size, size))
            answers.append(result)
            if group in ("pair", "chain"):
                batch.append((text, size - 1, size))
                answers.append((9, 0, 0))
        data, raw = bind.execute(runners, batch)
        rows = list(bind.REQ.iter_unpack(raw))
        for i, (actual, expect) in enumerate(zip(rows, answers, strict=True)):
            assert actual == expect, (i, batch[i], actual, expect)
        print("sanitize", sanitize, *runners)
        print("kind", dict(sorted(Counter(row[0] for row in rows).items())))
        print("sha256", sha256(data + raw).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--oracle", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    run(args.oracle, args.sanitize)
