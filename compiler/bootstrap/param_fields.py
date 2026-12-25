"""Differential checks of direct parameter fields against the Python AST."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import tempfile

import copy_fields
import guard_check
import member_patch
import names_check
import order_check
import param_patch
import param_preview
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
from syntax01 import Error, Node

BASE = "01e8f56bbe1792c4adedc3416fb496170bba7937"


class Reference(direct.Reference):
    def __init__(self, source):
        self.methods = set()
        super().__init__(source)
        self.before = self.targets.copy()
        owners, records = {}, {}
        for index, lo, hi, _, body, _ in self.tree.heads:
            name = self.items[index][0]
            spans = self.tree.spans[lo:hi]
            if body:
                params = self.tree.functions[name][1]
                for at, _, _ in spans:
                    t = params[self.items[at][0]]
                    owners[at + 1] = t[5:] if t.startswith("&mut ") else t.removeprefix("&")
            elif name not in self.tree.entities:
                records[name] = {self.items[at][0]: at + 1 for at, _, _ in spans}

        self.fields = {}
        for use, name in self.reads:
            owner = owners.get(self.before[use])
            if owner not in records or use in self.methods:
                continue
            at = use + 1
            while self.items[at][0] == ")":
                at += 1
            assert self.items[at][0] == "." and self.items[at + 1][0] == name
            assert not self.before[at + 1]
            self.fields[at + 1] = self.targets[at + 1] = records[owner].get(name, 0)

    def expression(self, env, x, fn):
        if isinstance(x, Node) and x.op == "call":
            head = x.args[0]
            if head.op == "field" and head.args[0].op == "id":
                self.methods.add(self.indices[head.args[0].pos])
        super().expression(env, x, fn)


def program():
    return param_patch.program()


def ordered():
    return member_patch.ordered(order_check.program())


PAIR = "struct A { n:i32 }\nstruct B { n:bool }\n"


def directed():
    for _, text in param_preview.cases():
        yield text
    for body in (
        "return a.n()",
        "return (a.n)(a.n)",
        "return a.n + a.n()",
        "return a.n.n",
        "return a.n + n() + n()",
        "return a.n + f(a)",
        "if a.n>0{let a=1\nreturn a.n}\nreturn a.n",
        "return a.wrong + a.n",
        "return ((a)).n",
    ):
        yield PAIR + f"fn f(a:&A)->i32{{{body}}}\nfn n()->i32{{return 0}}"
    yield "fn f(A:&A)->i32{return A.n}\n" + PAIR
    yield PAIR + "fn f(a:A)->i32{return a.n}\nfn g(a:B)->bool{return a.n}"
    yield "struct T { k:A }\n" + PAIR + "fn f(a:&T)->i32{return a.k.n}"
    yield "fn f(a:String)->usize{return a.byte_len}"
    yield "fn f(a:&Array<i32>)->usize{return a.len}"
    yield "struct A { len:i32 }\nfn f(a:A)->i32{return a.len}"
    yield "struct A { n:i32 }\nfn f(p:&mut A,h:Job?,s:&Store<Job>)->i32{\n" + (
        "if let a=s[h] && p.n>0{return p.n+a.n}\nreturn p.n\n}\nentity Job { key:usize\n n:i32 }")
    yield PAIR + snapshot_ref.example(
        "let t=make(3)\nlet u=t\nif let x=t[h]{return p.n+x.cost}",
        "p:A,h:Job?")
    yield PAIR + snapshot_ref.example(
        "if let x=a[h]{a.delete(h)\nreturn p.n+x.cost}", "p:A,h:Job?,a:&mut Store<Job>")
    left, right = names_check.collision()
    yield (f"struct T {{ {left}:i32\n {right}:i32 }}\n"
           f"fn f(a:T)->i32{{return a.{left}+a.{right}}}")


def matrix():
    for typ, name, receiver, body, reverse in product(
        ("A", "&A", "&mut A", "B", "& &A", "&mut &A", "A?", "&Array<A>", "Missing", "String"),
        ("n", "bad"), ("a", "((a))", "v", "unknown"),
        ("return {x}", "return {x}()", "return {x}.n", "{x}=2\nreturn 0",
         "ghost()\nreturn {x}", "if flag{{return {x}}}\nreturn 0"),
        (False, True),
    ):
        expr = body.format(x=f"{receiver}.{name}")
        fn = f"fn f(a:{typ},flag:bool)->i32{{let v=a\n{expr}}}\n"
        yield fn + PAIR if reverse else PAIR + fn


def wide(n):
    fields = "".join(f" v{i}:i32\n" for i in range(n))
    body = "".join(f"let r{i}=p.v{n-i-1}\n" for i in range(n))
    return f"struct S {{\n{fields}}}\nfn f(p:&S)->i32{{\n{body}return p.v0}}"


def run(root, args):
    before = guard_check.build(root, direct.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs, semantic=True):
        return direct.compare(label, docs, before, after, consumer if semantic else None,
                              reference=Reference)

    c = check("directed", directed())
    assert all(c[k] for k in ("ok", "missing", "E_TYPE", "E_UNKNOWN", "E_MUT", "E_MOVE"))
    # Compare against the exact module previously used to predict coverage.
    control = ordered()
    c = check("ordered", [control])
    assert c["accepted_fields"] == c["resolved"] == 47
    print("ordered 0/47 -> 47/47", flush=True)
    direct.limits(before, after, reference=Reference, extra=directed())
    if args.smoke:
        return

    files, syntax = [], 0
    for _, text in snapshot_ref.files(copy_fields.BASE, 125):
        try:
            ref = Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
            syntax += 1
        else:
            assert dict(param_preview.prepare(text)[1]) == {k: v for k, v in ref.fields.items() if v}
            files.append(text)
    assert syntax == 2 and len(files) == 123
    c = check("preview", files)
    assert c["resolved"] == 189 and c["accepted_fields"] == 162
    current = []
    for _, text in snapshot_ref.files(BASE, 126):
        try:
            Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
        else:
            current.append(text)
    assert len(current) == 124
    check("files", current)
    check("candidate", [program()])
    c = check("matrix", matrix())
    assert c["sources"] == 960 and 0 < c["accepted_fields"] < c["resolved"]
    c = check("wide", [wide(n) for n in (1, 128, 4096)], semantic=False)
    assert c["resolved"] == 1 + 128 + 4096 + 3


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--kits", type=Path, nargs=2)
    mode.add_argument("--order", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        if args.order:
            inputs = chain(directed(), snapshot_field_order.collisions(), direct.six(),
                           [ordered(), program()], () if args.smoke else matrix())
            snapshot_field_order.run(Path(work), args, before=direct.program, after=program,
                                     reference=Reference, inputs=inputs)
        else:
            run(Path(work), args)
