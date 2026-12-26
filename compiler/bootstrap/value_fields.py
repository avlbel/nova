"""Independently resolve fields after one inferred copy of a value parameter."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import tempfile

import copy_fields
import guard_check
import member_coverage
import param_fields
import result_fields
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
import value_patch
from syntax01 import Error


class Reference(result_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields, self.origins = {}, {}
        kinds, values = member_coverage.initializers(self)
        params, records = {}, {}
        for at, lo, hi, _, body, _ in self.tree.heads:
            name = self.items[at][0]
            spans = self.tree.spans[lo:hi]
            if body:
                types = self.tree.functions[name][1]
                for i, _, _ in spans:
                    params[i] = types[self.items[i][0]]
            elif name not in self.entities:
                records[name] = {self.items[i][0]: i + 1 for i, _, _ in spans}

        for use, name in self.reads:
            decl = self.before[use] - 1
            if (kinds.get(decl) not in ("let/id", "var/id")
                    or self.roles[decl] != "decl" or use in self.methods):
                continue
            origin = self.indices[values[decl].pos]
            owner = params.get(self.before[origin] - 1)
            if owner not in records:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == name
            assert not self.before[i + 1]
            self.origins[i + 1] = kinds[decl].split("/")[0]
            self.fields[i + 1] = self.targets[i + 1] = records[owner].get(name, 0)


def program():
    return value_patch.program()


PAIR = param_fields.PAIR
TWO = PAIR + """fn f(a:A,b:B)->i32{
 let x=a
 var y=b
 if y.n{return x.n}
 return 0
}"""


def directed():
    yield TWO
    yield PAIR + "fn f(a:A,x:Array<A>)->i32{let p=a\nlet y=x\nreturn p.n+x[0].n}"
    for body in (
        "let p=a\nreturn p.n", "var p=a\np.n=1\nreturn ((p)).n",
        "let p=((a))\nreturn (p).n", "var p=a\np=other\nreturn p.n",
        "var p=a\np=b\nreturn p.n", "var p=a\np=p.n\nreturn p.n",
        "var p=a\nif b.n{p=other}\nreturn p.n",
        "let p=a\np.n=2\nreturn p.n", "let p=a\nreturn p.unknown",
        "let p=a\nreturn p.n()", "let p=a\nreturn p.n.missing",
        "let p=a\nlet p=b\nreturn p.n", "let a=b\nlet p=a\nreturn p.n",
        "let p=b\nif p.n{let p=a\nreturn p.n}\nreturn 0",
        "if b.n{let p=a\nreturn p.n}\nreturn p.n",
        "if b.n{var p=b\nif p.n{return 0}}\nlet p=a\nreturn p.n",
        "let p=a\nvar q=p\nreturn q.n", "let p=a\nlet q=other\nreturn p.n+q.n",
        "let p:A=a\nreturn p.n", "var p:B=a\nreturn p.n",
        "let p=absent\nreturn p.n", "absent()\nlet p=a\nreturn p.missing",
        "let p=a\np.n=absent()\nreturn p.n", "let p=a\nreturn a.n+p.n",
        "let p=a\nreturn p.n+f(a,b,other)", "let p=a\nreturn p.n+n()",
    ):
        yield f"fn f(a:A,b:B,other:A)->i32{{{body}}}\nfn n()->i32{{return 1}}\n" + PAIR
    for ty in ("&A", "&mut A", "i32", "Array<A>", "Missing"):
        yield PAIR + f"fn f(a:{ty})->i32{{let p=a\nreturn p.n}}"
    yield "entity E{n:i32}\nfn f(a:E)->i32{var p=a\nreturn p.n}"
    yield PAIR + "fn f(a:A)->i32{let p=a\nreturn p.n}\nfn g(a:B)->bool{let p=a\nreturn p.n}"
    yield PAIR + "fn a()->B{return B{n:true}}\nfn f(a:A)->i32{var p=a\nlet q=a()\nif q.n{return p.n}\nreturn 0}"
    yield result_fields.FACTORIES.replace("make", "get_a") + snapshot_ref.example(
        "if let x=a[h]{let y=get_a()\nlet z=y\nreturn y.n+z.n+x.cost}")


def matrix():
    for ty, init, head, body, reverse in product(
        ("A", "B", "&A", "&mut A", "Array<A>", "i32"),
        ("a", "((a))", "missing", "a[0]"),
        ("let p", "var p", "let p:A", "var p:B"),
        ("return p.n", "return p.n()", "return p.bad", "p.n=1\nreturn p.n",
         "if b{return ((p)).n}\nreturn 0", "ghost()\nreturn p.n", "p=other\nreturn p.n"),
        (True, False),
    ):
        fn = f"fn f(a:{ty},other:A,b:bool)->i32{{{head}={init}\n{body}}}\n"
        yield fn + PAIR if reverse else PAIR + fn


def wide(n):
    return (PAIR + "fn f(a:A)->i32{\nvar t:i32=0\n" +
            "".join(f"var x{i}=a\nt=t+x{i}.n\n" for i in range(n)) +
            "return t\n}")


def run(root, args):
    before = guard_check.build(root, result_fields.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs):
        return direct.compare(label, docs, before, after, consumer, reference=Reference)

    c = check("owners", [TWO])
    assert c["accepted_fields"] == c["resolved"] == len(set(Reference(TWO).fields.values())) == 2
    print("two owners 2", flush=True)
    c = check("directed", directed())
    assert all(c[k] for k in ("ok", "missing", "E_TYPE", "E_UNKNOWN", "E_MUT", "E_MOVE", "E_CYCLE"))
    direct.limits(before, after, reference=Reference, extra=directed())
    if args.smoke:
        return
    docs = []
    for _, text in snapshot_ref.files(copy_fields.BASE, 125):
        try:
            Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
        else:
            docs.append(text)
    assert len(docs) == 123
    c = check("coverage", docs)
    assert c["accepted_fields"] == 168 and c["accepted_with_fields"] == 3
    check("previous", result_fields.directed())
    check("candidate", [program()])
    c = check("matrix", matrix())
    assert c["sources"] == 1344 and 0 < c["accepted_fields"] < c["resolved"]
    c = direct.compare("wide", [wide(n) for n in (1, 128, 4096)], before, after, reference=Reference)
    assert c["resolved"] == 1 + 128 + 4096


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
                           [param_fields.ordered(), program()], () if args.smoke else matrix())
            snapshot_field_order.run(Path(work), args, before=result_fields.program, after=program,
                                     reference=Reference, inputs=inputs)
        else:
            run(Path(work), args)
