"""Model field owners for one let initialized by Pool.get/get_mut or Store.read."""

from itertools import product
import sys

import array_fields
import member_coverage
import method_patch
import profile_fields

PAIR = "struct A{n:i32}\nentity B{key:usize\nn:bool}\n"
TWO = PAIR + """fn f(a:&Pool<A>,b:&Store<B>,k:Link<A>,h:B?)->i32{
 let x=a.get(k)
 let y=b.read(h)
 if y.n{return x.n}
 return 0
}"""
ADDED, FILES, CASES = 39, 7, 840


class Reference(array_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields, self.origins = {}, {}
        kinds, values = member_coverage.initializers(self)
        bases = member_coverage.parameters(self)
        for i, expr in values.items():
            if kinds[i] in ("let/init", "var/init") and self.roles[i] == "decl":
                bases[i] = expr.args[0]
        owners = {}
        for at, lo, hi, _, body, _ in self.tree.heads:
            if body:
                continue
            name = self.items[at][0]
            fields = {self.items[i][0]: i + 1 for i, _, _ in self.tree.spans[lo:hi]}
            if name in self.entities:
                owners[f"Store<{name}>", "read"] = fields
            else:
                for method in ("get", "get_mut"):
                    owners[f"Pool<{name}>", method] = fields
        for use, word in self.reads:
            decl = self.before[use] - 1
            if (kinds.get(decl) != "let/call" or self.roles[decl] != "decl"
                    or use in self.methods):
                continue
            head, args = values[decl].args
            if len(args) != 1 or head.op != "field" or head.args[0].op != "id":
                continue
            base, method = head.args
            typ = bases.get(self.before[self.indices[base.pos]] - 1)
            fields = owners.get((typ, method))
            if fields is None:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == word
            assert not self.before[i + 1]
            self.origins[i + 1] = method
            self.fields[i + 1] = self.targets[i + 1] = fields.get(word, 0)


def program():
    return method_patch.program()


ARGS = "a:&mut Pool<A>,b:&Store<B>,k:Link<A>,h:B?"


def directed():
    yield TWO
    for body in (
        "let x=a.get(k)\nreturn x.n", "let x=a.get_mut(k)\nx.n=2\nreturn x.n",
        "let x=(a).get(k)\nreturn ((x)).n", "let x=(a.get)(k)\nreturn x.n",
        "let x=a.get(k)\nreturn x.bad", "let x=a.get(k)\nreturn x.n()",
        "let x=a.get(k)\nx.n=0\nreturn x.n", "let x=a.get(k)\nreturn x.n.bad",
        "let x=a.get(k)\nlet y=x\nreturn y.n", "var x=a.get(k)\nreturn x.n",
        "let x:&A=a.get(k)\nreturn x.n", "let x=a.get_mut(k)\nlet y=a.get(k)\nreturn x.n+y.n",
        "let x=a.get(k)\nlet x=b.read(h)\nreturn x.n", "let x=a.get()\nreturn x.n",
        "let x=b.read(h)\nx.n=true\nreturn 1", "let x=b.read(h)\nif x.n{return 1}\nreturn 0",
        "let x=a.get(k,k)\nreturn x.n", "let x=a.get(ghost())\nreturn x.n",
        "ghost()\nlet x=b.read(h)\nreturn x.bad", "let x=other.get(k)\nreturn x.n",
        "let x=a.read(k)\nreturn x.n", "let x=b.get(h)\nreturn x.n",
        "let x=a.get(k).get(k)\nreturn x.n", "let x=a.get(k)\nreturn f(a,b,k,h)+x.n",
        "if b.has(h){let x=b.read(h)\nif x.n{return 1}}\nreturn x.n",
        "let x=b.read(h)\nif x.n{let x=a.get(k)\nreturn x.n}\nreturn 1",
        "var p=Pool<A>()\nlet x=p.get(k)\nreturn x.n",
        "var p=Pool<A>()\nlet moved=p\nlet x=p.get(k)\nreturn x.n",
        "var p=Pool<A>()\nlet moved=p\nlet x=moved.get(k)\nreturn x.n",
        "var p:Pool<A> = Pool<A>()\nlet x=p.get(k)\nreturn x.n",
        "var p=Store<B>(1)\nlet x=p.read(h)\nif x.n{return 1}\nreturn 2",
        "var p=Array<A>()\nlet x=p.get(k)\nreturn x.n",
    ):
        yield PAIR + f"fn f({ARGS})->i32{{{body}}}"


def matrix():
    for ty, call, head, body, reverse in product(
        ("Pool<A>", "&Pool<A>", "&mut Pool<A>", "&Store<B>", "Store<B>", "&Array<A>", "&Pool<B>"),
        ("get(k)", "get_mut(k)", "read(h)", "get()", "read(h,h)"),
        ("let x", "var x", "let x:&A"),
        ("return x.n", "return x.bad", "return x.n()", "x.n=1\nreturn x.n"),
        (True, False),
    ):
        fn = f"fn f(p:{ty},k:Link<A>,h:B?)->i32{{{head}=p.{call}\n{body}}}\n"
        yield fn + PAIR if reverse else PAIR + fn


def wide(n):
    return (PAIR + "fn f(p:&Pool<A>,k:Link<A>)->i32{\nvar t:i32=0\n" +
            "".join(f"let x{i}=p.get(k)\nt=t+x{i}.n\n" for i in range(n)) +
            "return t\n}")


if __name__ == "__main__":
    profile_fields.main(array_fields, sys.modules[__name__])
