"""Independent AST oracle for direct fields of indexed array parameters."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import tempfile

import bind_check
import copy_fields
import guard_check
import indexed_patch
import param_fields as params
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
from syntax01 import Error, Node, Parser

BASE = "c1b0c58b29a9ef8d1300fbc06b88c285d8af0364"


class Reference(params.Reference):
    def __init__(self, source):
        self.indexed = []
        self.heads = set()
        super().__init__(source)
        self.parameters = self.fields
        self.before = self.targets.copy()
        self.fields = {}
        arrays, records = {}, {}
        for at, lo, hi, _, body, _ in self.tree.heads:
            name = self.items[at][0]
            spans = self.tree.spans[lo:hi]
            if body:
                signature = self.tree.functions[name][1]
                for i, _, _ in spans:
                    t = signature[self.items[i][0]]
                    t = t[5:] if t.startswith("&mut ") else t.removeprefix("&")
                    if t.startswith("Array<") and t.endswith(">"):
                        arrays[i + 1] = t[6:-1]
            elif name not in self.entities:
                records[name] = {self.items[i][0]: i + 1 for i, _, _ in spans}

        # A Python postfix node carries the start position of the expression.
        # Locate its member token using the bracket pair after the base id.
        stack, close = [], {}
        for i, (word, _) in enumerate(self.items):
            if word == "[":
                stack.append(i)
            elif word == "]":
                close[stack.pop()] = i
        assert not stack
        for field in self.indexed:
            if id(field) in self.heads:
                continue
            index, word = field.args
            use = self.indices[index.args[0].pos]
            owner = arrays.get(self.before[use])
            if owner not in records:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            i = close[i] + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == word
            assert not self.before[i + 1] and i + 1 not in self.fields
            self.fields[i + 1] = self.targets[i + 1] = records[owner].get(word, 0)

    def expression(self, env, x, fn):
        if isinstance(x, Node):
            if x.op == "call":
                self.heads.add(id(x.args[0]))
            if x.op == "field" and x.args[0].op == "index" and x.args[0].args[0].op == "id":
                self.indexed.append(x)
        super().expression(env, x, fn)


def program():
    return indexed_patch.program()


def directed():
    yield params.PAIR + "fn f(a:&Array<A>,b:&Array<B>)->i32{if b[0].n{return ((a)[0]).n}\nreturn 0}"
    for body in (
        "return a[i].n", "return ((a)[i]).n", "return a[i].bad", "return a[i].n()",
        "return (a[i].n)(a[i].n)", "return a[i].n.n", "return a[i][i].n",
        "return a[a[i].n].n", "return a[n()].n+n()", "return a[ghost()].n",
        "ghost()\nreturn a[i].n", "let p=a[i]\nreturn p.n", "let q=a\nreturn q[i].n",
        "a[i].n=3\nreturn a[i].n", "return a[i].n + f(a,i)",
        "if a[i].n>0{let a=1\nreturn a[i].n}\nreturn a[i].n",
    ):
        yield params.PAIR + f"fn f(a:&Array<A>,i:usize)->i32{{{body}}}\nfn n()->usize{{return 0}}"
    yield "fn f(a:&mut Array<A>){a[0].n=a[1].n}\n" + params.PAIR
    yield "struct T { k:A }\n" + params.PAIR + "fn f(a:&Array<T>)->i32{return a[0].k.n}"
    yield "struct I { v:usize }\n" + params.PAIR + (
        "fn f(a:&Array<A>,b:&Array<I>)->i32{return a[b[0].v].n}")
    yield params.PAIR + "fn f(a:Array<A>)->i32{let b=a\nreturn a[0].n}"
    yield params.PAIR + snapshot_ref.example(
        "if let x=a[h] && p[0].n>0{return p[0].n+x.cost+one.n}", "p:&Array<A>,one:A,h:Job?,a:&Store<Job>")
    yield "struct S { len:i32 }\nfn f(p:&Array<S>)->i32{return p[0].len}"
    yield "struct S { n:i32 }\nfn f(p:&Array<S>)->i32{return p.n}"
    yield "struct S { n:i32 }\nfn f(p:&S)->i32{return p[0].n}"


def matrix():
    for typ, name, receiver, body, reverse in product(
        ("Array<A>", "&Array<A>", "&mut Array<A>", "&Array<B>", "& &Array<A>",
         "Array<&A>", "Array<Array<A>>", "Array<Missing>", "Array<i32>", "A"),
        ("n", "bad"), ("a[0]", "((a)[n()])", "q[0]", "unknown[0]"),
        ("return {x}", "return {x}()", "return {x}.n", "{x}=2\nreturn 0",
         "ghost()\nreturn {x}", "if flag{{return {x}}}\nreturn 0"),
        (False, True),
    ):
        expr = body.format(x=f"{receiver}.{name}")
        fn = f"fn f(a:{typ},flag:bool)->i32{{let q=a\n{expr}}}\nfn n()->usize{{return 0}}\n"
        yield fn + params.PAIR if reverse else params.PAIR + fn


def nested(n):
    return "struct S { n:usize }\nfn f(p:&Array<S>)->usize{return " + "p["*n + "0" + "].n"*n + "}"


def run(root, args):
    before = guard_check.build(root, params.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs, semantic=True):
        return direct.compare(label, docs, before, after, consumer if semantic else None,
                              reference=Reference)

    c = check("ordered", [params.ordered()])
    assert c["accepted_fields"] == c["resolved"] == 56
    print("ordered 0/56 -> 56/56", flush=True)
    c = check("directed", directed())
    assert all(c[k] for k in ("ok", "missing", "E_TYPE", "E_UNKNOWN", "E_MUT", "E_MOVE"))
    direct.limits(before, after, reference=Reference, extra=directed())
    if args.smoke:
        return
    for label, base, size in (("coverage", copy_fields.BASE, 125), ("current", BASE, 127)):
        docs = []
        for _, text in snapshot_ref.files(base, size):
            try:
                Reference(text)
            except Error as e:
                assert e.code == "E_SYNTAX"
            else:
                docs.append(text)
        assert len(docs) == size-2
        c = check(label, docs)
        if label == "coverage":
            assert c["accepted_fields"] == 27 and c["accepted_with_fields"] == 17
    check("previous", params.directed())
    check("candidate", [program()])
    c = check("matrix", matrix())
    assert c["sources"] == 960 and 0 < c["accepted_fields"] < c["resolved"]
    c = check("nested", [nested(n) for n in (1, 16, 32)], semantic=False)
    assert c["resolved"] == 49
    # Closed-form expectation for a depth beyond the recursive Python oracle.
    text = nested(4096)
    items = Parser(text).items
    field, *sites = [i for i, (word, _) in enumerate(items) if word == "n"]
    assert len(sites) == 4096
    batch = [(text, len(items), len(items))]
    tables = []
    for runner in (before, after):
        _, data = bind_check.execute(runner, batch)
        (status, at, targets, high), = bind_check.unpack(data, 1)
        assert not status and at == len(items) - 1
        tables.append((list(targets), high))
    for site in sites:
        assert not tables[0][0][site]
        tables[0][0][site] = field + 1
    assert tables[0] == tables[1]
    print("deep", len(sites), high)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--kits", type=Path, nargs=2)
    mode.add_argument("--order", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        if args.order:
            inputs = chain(directed(), snapshot_field_order.collisions(), direct.six(),
                           [params.ordered(), program()], () if args.smoke else matrix())
            snapshot_field_order.run(Path(work), args, before=params.program, after=program,
                                     reference=Reference, inputs=inputs)
        else:
            run(Path(work), args)
