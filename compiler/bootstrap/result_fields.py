"""Compare B4 field targets for inferred locals with the Python syntax tree."""

from argparse import ArgumentParser
from collections import Counter
from itertools import chain, product
from pathlib import Path
import tempfile

import copy_fields
import guard_check
import let_fields
import member_coverage
import param_fields
import result_patch
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
from syntax01 import Error


class Reference(let_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields = {}
        self.origins = {}
        kinds, values = member_coverage.initializers(self)
        records = {self.items[at][0]: {self.items[i][0]: i+1 for i, _, _ in self.tree.spans[lo:hi]}
                   for at, lo, hi, _, body, _ in self.tree.heads
                   if not body and self.items[at][0] not in self.entities}
        for use, name in self.reads:
            decl = self.before[use] - 1
            if (kinds.get(decl) not in ("let/call", "var/call")
                    or self.roles[decl] != "decl" or use in self.methods):
                continue
            head = values[decl].args[0]
            if head.op != "id" or head.args[0] not in self.tree.functions:
                continue
            result = self.tree.functions[head.args[0]][2]
            if result not in records:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == name
            assert not self.before[i + 1]
            self.origins[i + 1] = kinds[decl].split("/")[0]
            self.fields[i + 1] = self.targets[i + 1] = records[result].get(name, 0)


def program():
    return result_patch.program()


FACTORIES = param_fields.PAIR + """fn make()->A{return A{n:40}}
fn flag()->B{return B{n:true}}
fn echo(x:A)->A{return x}
"""


def directed():
    for body in (
        "let p=make()\nreturn p.n", "var p=make()\np.n=1\nreturn p.n",
        "var p=make()\np=echo(make())\nreturn ((p)).n",
        "let p=(echo)((echo)(make()))\nreturn p.n",
        "let p=make()\nreturn p.missing", "let p=make()\nreturn p.n()",
        "let p=make()\np.n=0\nreturn 1", "let p=make()\nreturn p.n.bad",
        "var p=make()\np=flag()\nreturn p.n", "var p=make()\np=p.n\nreturn p.n",
        "var p=make()\nif b{p=A{n:2}}\nreturn p.n",
        "let p=make()\nlet p=flag()\nreturn p.n",
        "let p=flag()\nif p.n{let p=make()\nreturn p.n}\nreturn 0",
        "if b{let p=flag()\nif p.n{return 0}}\nvar p=make()\nreturn p.n",
        "if b{var p=make()\nreturn p.n}\nreturn p.n",
        "let make=flag()\nlet p=make()\nif make.n{return p.n}\nreturn 1",
        "let p:A=make()\nreturn p.n", "var p:B=make()\nreturn p.n",
        "let p=make()\nlet q=p\nreturn q.n", "let p=ghost()\nreturn p.n",
        "let p=make(ghost())\nreturn p.n", "ghost()\nlet p=make()\nreturn p.n",
        "let p=echo()\nreturn p.n", "let p=echo(flag())\nreturn p.n",
        "let p=make()()\nreturn p.n", "let p=x.unknown()\nreturn p.n",
        "var p=make()\nreturn f(b)+p.n", "let p=make()\nreturn n()+p.n",
    ):
        yield f"fn f(b:bool)->i32{{{body}}}\nfn n()->i32{{return 2}}\n" + FACTORIES
    yield FACTORIES + "fn f(a:Array<A>)->i32{let p=make()\nlet q=a\nreturn p.n+a[0].n}"
    yield FACTORIES + "fn f(a:&A)->&A{return a}\nfn g(a:&A)->i32{let p=f(a)\nreturn p.n}"
    yield FACTORIES + "fn f(){}\nfn g()->i32{let p=f()\nreturn p.n}"
    yield FACTORIES + "fn f()->Missing{return make()}\nfn g()->i32{let p=f()\nreturn p.n}"
    yield FACTORIES.replace("make", "get_a") + snapshot_ref.example(
        "if let x=a[h]{let y=get_a()\nreturn y.n+x.cost}")
    yield "entity E{n:i32}\nfn f()->E{return E{n:0}}\nfn g()->i32{let p=f()\nreturn p.n}"


def matrix():
    for init, head, body, reverse in product(
        ("make()", "(flag)()", "echo(make())", "echo(unknown())", "make(1)",
         "make().n()", "unknown()", "echo", "make()()", "make().n"),
        ("let p", "var p", "let p:A", "var p:B"),
        ("return p.n", "return p.n()", "return p.bad", "p.n=1\nreturn p.n",
         "if b{return ((p)).n}\nreturn 0", "ghost()\nreturn p.n", "p=make()\nreturn p.n"),
        (True, False),
    ):
        fn = f"fn f(b:bool)->i32{{{head}={init}\n{body}}}\n"
        yield fn + FACTORIES if reverse else FACTORIES + fn


def wide(n):
    return (FACTORIES + "fn f()->i32{\nvar total:i32=0\n" +
            "".join(f"var a{i}=echo(make())\ntotal=total+a{i}.n\n" for i in range(n)) +
            "return total\n}")


def run(root, args):
    before = guard_check.build(root, let_fields.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs):
        return direct.compare(label, docs, before, after, consumer, reference=Reference)

    fixed = param_fields.ordered()
    assert Counter(Reference(fixed).origins.values()) == {"let": 52, "var": 66}
    c = check("ordered", [fixed])
    assert c["accepted_fields"] == c["resolved"] == 118
    print("ordered let 52 var 66", flush=True)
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
    assert c["accepted_fields"] == 11 and c["accepted_with_fields"] == 3
    check("previous", let_fields.directed())
    check("candidate", [program()])
    c = check("matrix", matrix())
    assert c["sources"] == 560 and 0 < c["accepted_fields"] < c["resolved"]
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
            snapshot_field_order.run(Path(work), args, before=let_fields.program, after=program,
                                     reference=Reference, inputs=inputs)
        else:
            run(Path(work), args)
