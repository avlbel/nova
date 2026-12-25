"""Field targets on immutable locals initialized by one direct index."""

from argparse import ArgumentParser
from itertools import chain, product
from pathlib import Path
import tempfile

import copy_fields
import guard_check
import indexed_fields
import member_coverage
import param_fields
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
from snapshot_patch import change
from syntax01 import Error


class Reference(indexed_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields = {}
        params = member_coverage.parameters(self)
        kinds, values = member_coverage.initializers(self)
        records = {self.items[at][0]: {self.items[i][0]: i+1 for i, _, _ in self.tree.spans[lo:hi]}
                   for at, lo, hi, _, body, _ in self.tree.heads
                   if not body and self.items[at][0] not in self.entities}
        for use, name in self.reads:
            decl = self.before[use] - 1
            if (kinds.get(decl) != "let/index" or self.roles[decl] != "decl"
                    or use in self.methods):
                continue
            base = values[decl].args[0]
            if base.op != "id":
                continue
            typ = params.get(self.before[self.indices[base.pos]] - 1, "")
            if not typ.startswith("Array<") or typ[6:-1] not in records:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == name
            assert not self.before[i + 1]
            self.fields[i + 1] = self.targets[i + 1] = records[typ[6:-1]].get(name, 0)


def program():
    source = indexed_fields.program()
    start = source.index("fn receiver_lists(")
    end = source.index("fn resolve_fields(", start)
    prefix, body, rest = source[:start], source[start:end], source[end:]
    prefix = change(prefix, "&heads, &fields, &nodes, &mut targets, &mut local)",
                    "&heads, &fields, &stmts, &nodes, &mut targets, &mut local)")
    body = change(body, "nodes: &Array<Expr>", "stmts: &Array<Stmt>, nodes: &Array<Expr>")
    body = change(body, "    var i: usize = 1", """    indexed_locals(&stmts, &nodes, &targets, &mut local)
    var i: usize = 1""")
    body = change(body, "    var j: usize = 0", """    var k: usize = 0
    while k < stmts.len {
        let s = stmts[k]
        if s.kind == 2 { local[s.at + 1] = 0 }
        k = k + 1
    }
    var j: usize = 0""")
    return prefix + body + rest + Path(__file__).with_suffix(".nova").read_text()


def directed():
    for body in (
        "let p=a[i]\nreturn p.n", "let p=(a)[i]\nreturn ((p)).n", "let p=a[i]\nreturn p.bad",
        "let p=a[i]\nreturn p.n()", "let p=a[i]\nreturn (p.n)(p.n)",
        "let p=a[i]\np.n=1\nreturn p.n", "let p=a[i]\nreturn p.n.n",
        "let p=a[i]\nlet q=p\nreturn q.n", "var p=a[i]\nreturn p.n",
        "let p:A=a[i]\nreturn p.n", "let p=&a[i]\nreturn p.n",
        "let b=a\nlet p=b[i]\nreturn p.n", "let p=a[i][i]\nreturn p.n",
        "let p=a[i]\nlet p=b[i]\nreturn p.n", "let a=a[i]\nreturn a.n",
        "if flag{let p=a[i]\nreturn p.n}\nreturn p.n",
        "if flag{let p=b[i]\nif p.n{return 0}}\nlet p=a[i]\nreturn p.n",
        "let p=a[ghost()]\nreturn p.n", "ghost()\nlet p=a[i]\nreturn p.n",
        "let p=a[i]\nreturn f(a,b,i,flag)+p.n",
    ):
        yield param_fields.PAIR + f"fn f(a:&Array<A>,b:&Array<B>,i:usize,flag:bool)->i32{{{body}}}"
    yield param_fields.PAIR + snapshot_ref.example(
        "if let x=a[h]{let y=p[0]\nreturn y.n+x.cost+p[1].n}", "a:&Store<Job>,h:Job?,p:&Array<A>")
    yield param_fields.PAIR + "fn f(a:Array<A>)->i32{let b=a\nlet p=a[0]\nreturn p.n}"


def matrix():
    for typ, init, head, body, reverse in product(
        ("Array<A>", "&mut Array<A>", "&Array<B>", "&Array<i32>", "A", "&Array<Missing>"),
        ("a[0]", "((a)[n()])", "a[a[0].n]", "q[0]"), ("let p", "var p", "let p:A"),
        ("return p.n", "return p.n()", "return p.bad", "p.n=1\nreturn 0",
         "if flag{return p.n}\nreturn 0", "ghost()\nreturn p.n"),
        (True, False),
    ):
        fn = f"fn f(a:{typ},flag:bool)->i32{{{head}={init}\n{body}}}\nfn n()->usize{{return 0}}\n"
        yield fn + param_fields.PAIR if reverse else param_fields.PAIR + fn


def run(root, args):
    before = guard_check.build(root, indexed_fields.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs):
        return direct.compare(label, docs, before, after, consumer, reference=Reference)

    c = check("ordered", [param_fields.ordered()])
    assert c["accepted_fields"] == c["resolved"] == 123
    print("ordered 0/123 -> 123/123", flush=True)
    c = check("directed", directed())
    assert all(c[k] for k in ("ok", "missing", "E_TYPE", "E_UNKNOWN", "E_MUT", "E_MOVE"))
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
    assert c["accepted_fields"] == 28 and c["accepted_with_fields"] == 9
    check("previous", indexed_fields.directed())
    check("candidate", [program()])
    c = check("matrix", matrix())
    assert c["sources"] == 864 and 0 < c["accepted_fields"] < c["resolved"]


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
            snapshot_field_order.run(Path(work), args, before=indexed_fields.program, after=program,
                                     reference=Reference, inputs=inputs)
        else:
            run(Path(work), args)
