"""Differential probe of snapshot fields after inferred, immutable local copies."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
import re
import tempfile

import guard_check
import snapshot_check
import snapshot_fields as direct
import snapshot_patch
import snapshot_ref
from syntax01 import Error

BASE = "6dbc033f315c6d75c10d8217dd335f646e3c838b"


class Reference(direct.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        copies = {}

        def visit(body):
            for stmt in body:
                if stmt.op in ("if", "while", "loop"):
                    visit(stmt.args[1])
                    visit(stmt.args[2])
                elif stmt.op == "let":
                    _, annotation, expr = stmt.args
                    at = self.indices[stmt.pos]
                    if annotation or expr.op != "id" or self.roles[at + 1] != "decl":
                        continue
                    source = self.before[self.indices[expr.pos]] - 2
                    owner = self.sites.get(source) or copies.get(source)
                    if owner:
                        copies[at] = owner

        for _, _, _, body in self.tree.functions.values():
            visit(body)
        self.resolve(copies)


def program():
    call = "        snapshot_fields(text, &tokens, &codes, &heads, &fields, &nodes,"
    replacement = "        copy_fields(text, &tokens, &codes, &heads, &fields, &stmts, &nodes,"
    source = snapshot_patch.change(direct.program(), call, replacement)
    return source + (direct.HERE / "copy_fields.nova").read_text()


def variants():
    # Keep every existing use. Only the guard gets a fresh name.
    pattern = re.compile(r"((?:if|while|&&) let )(\w+)( = [^\n{]*\{)")
    for text in direct.six():
        def copy(m):
            name = m[2]
            fresh = "original_" + name
            assert fresh not in text and not re.search(rf"\b{name}\b", m[3].split("]", 1)[1])
            return f"{m[1]}{fresh}{m[3]}\nlet {name}={fresh}\n"

        variant, count = pattern.subn(copy, text)
        assert count
        yield variant


def directed():
    for body in (
        "let y=x\nreturn y.cost+x.cost",
        "let y=((x))\nlet z=y\nreturn ((z)).cost",
        "let y=x\nreturn y.missing",
        "let y=x\nreturn y.cost.unknown",
        "let y=x\nif flag{let v=y\nreturn v.cost}\nreturn y.cost",
        "let y=x\nif let z=b[q]{let t=z\nreturn y.cost+t.cost}",
        "let y=x\nif let y=b[q]{return y.cost}",
        "let x=x\nreturn x.cost",
        "let y=x\nlet y=h\nreturn y.cost",
        "let y=x\nreturn unknown(y.cost)",
        "let y:Job=x\nreturn y.cost",
        "var y=x\nreturn y.cost",
        "let y=&x\nreturn y.cost",
        "let y=make(3)\nreturn y.cost",
        "let y=unknown\nreturn y.cost",
        "let y=x.cost\nreturn y.cost",
        "let y=x+x\nreturn y.cost",
        "let y=x\nreturn y.cost()",
        "let y=x\ny.cost=3\nreturn y.cost",
    ):
        yield snapshot_ref.example("if let x=a[h]{" + body + "}")
    yield snapshot_ref.example("while let x=b[q]{let y=x\nb.delete(q)\nreturn y.cost}")
    yield snapshot_ref.example("if let x=a[h]{let y=x}else{let y=x\nreturn y.cost}")
    yield snapshot_ref.example("if let x=a[h]{let y=x}\nreturn y.cost")
    yield snapshot_ref.example("if let x=a[h]{let y=x}\nif let x=b[q]{let y=x\nreturn y.cost}")
    yield snapshot_ref.example("let s=make(1)\nlet t=s\nif let x=s[h]{let y=x\nreturn y.cost}")


def matrix():
    for cond, store, key, decl, name, suffix in product(
        ("if", "while"), ("a", "b", "unknown", "make(2)"), ("h", "q", "flag", "missing"),
        ("let y=x", "let y=((x))", "var y=x", "let y:Job=x", "let y=&x", "let y=unknown"),
        ("y", "x"), ("cost", "bad", "cost.value", "key"),
    ):
        yield snapshot_ref.example(f"{cond} let x={store}[{key}]{{{decl}\nlet z={name}\nreturn z.{suffix}}}")


def chain(n):
    links = ["let v0=x", *(f"let v{i}=v{i-1}" for i in range(1, n))]
    return snapshot_ref.example("if let x=a[h]{\n" + "\n".join(links) + f"\nreturn v{n-1}.cost}}")


def run(root, args):
    before = guard_check.build(root, direct.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, texts, semantic=True):
        return direct.compare(label, texts, before, after, consumer if semantic else None,
                              reference=Reference)

    texts = list(variants())
    assert sum(sum(bool(x) for x in direct.Reference(s).fields.values()) for s in texts) == 0
    c = check("copies", texts)
    assert c["accepted_fields"] == c["resolved"] == 44 and c["ok"] == c["ir_ok"] == 6
    print("copies 0/44 -> 44/44", flush=True)
    originals = direct.six()
    assert sum(sum(bool(x) for x in direct.Reference(s).fields.values()) for s in originals) == 44
    assert not check("originals", originals)["resolved"]
    c = check("directed", directed())
    assert all(c[k] for k in ("resolved", "missing", "E_TYPE", "E_MOVE", "ok"))
    direct.limits(before, after, reference=Reference, extra=directed())
    if args.smoke:
        return
    files, syntax = [], 0
    for _, text in snapshot_ref.files(BASE, 125):
        try:
            Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
            syntax += 1
        else:
            files.append(text)
    assert syntax == 2 and len(files) == 123
    check("files", files)
    c = check("matrix", matrix())
    assert c["sources"] == 1536 and 0 < c["accepted_fields"] < c["resolved"]
    c = check("chain", [chain(n) for n in (1, 128, 4096)], semantic=False)
    assert c["resolved"] == 3


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--kits", type=Path, nargs=2)
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), opt.parse_args())
