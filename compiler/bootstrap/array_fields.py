"""Model fields reached through a local Array<T>() or mutable element copy."""

from itertools import product
import sys

import array_patch
import member_coverage
import profile_fields
import value_fields

PAIR = value_fields.PAIR
TWO = PAIR + """fn f()->i32{
 var a=Array<A>()
 var b=Array<B>()
 var x=a[0]
 if b[0].n{return x.n}
 return 0
}"""
ADDED, FILES, CASES = 70, 9, 768


class Reference(value_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields, self.origins = {}, {}
        kinds, values = member_coverage.initializers(self)
        arrays = {i: e.args[0] for i, e in values.items()
                  if kinds[i] in ("let/init", "var/init") and self.roles[i] == "decl"}
        params = member_coverage.parameters(self)
        records = {self.items[at][0]: {self.items[i][0]: i+1 for i, _, _ in self.tree.spans[lo:hi]}
                   for at, lo, hi, _, body, _ in self.tree.heads
                   if not body and self.items[at][0] not in self.entities}

        def resolve(base, use, word, kind):
            if base.op != "id":
                return
            decl = self.before[self.indices[base.pos]] - 1
            typ = arrays.get(decl, params.get(decl, "") if kind == "var" else "")
            if not typ.startswith("Array<") or typ[6:-1] not in records:
                return
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == word
            assert not self.before[i + 1] and i + 1 not in self.fields
            self.origins[i + 1] = kind
            self.fields[i + 1] = self.targets[i + 1] = records[typ[6:-1]].get(word, 0)

        opened, close = [], {}
        for i, (word, _) in enumerate(self.items):
            if word == "[":
                opened.append(i)
            elif word == "]":
                close[opened.pop()] = i
        assert not opened
        for field in self.indexed:
            if id(field) in self.heads:
                continue
            index, word = field.args
            base = index.args[0]
            i = self.indices[base.pos] + 1
            while self.items[i][0] == ")":
                i += 1
            resolve(base, close[i], word, "index")
        for use, word in self.reads:
            decl = self.before[use] - 1
            if (kinds.get(decl) not in ("let/index", "var/index")
                    or self.roles[decl] != "decl" or use in self.methods):
                continue
            resolve(values[decl].args[0], use, word, kinds[decl].split("/")[0])


def program():
    return array_patch.program()


def directed():
    yield TWO
    for body in (
        "return a[i].n", "return ((a)[i]).n", "return (a[b[i]]).n",
        "let x=a[i]\nreturn x.n", "var x=a[i]\nx.n=2\nreturn x.n",
        "let x=a[i]\nreturn x.bad", "return a[i].bad", "return a[i].n()",
        "let x=a[i]\nx.n=1\nreturn x.n", "var x=a[i]\nx=B{n:true}\nreturn x.n",
        "var x=a[i]\nx=A{n:2}\nreturn x.n", "let x=a[i]\nlet y=x\nreturn y.n",
        "var x=a[i]\nvar y=a[i]\nreturn x.n+y.n", "var x:A=a[i]\nreturn x.n",
        "var x=a[i]\nlet x=a[i]\nreturn x.n", "let a=Array<B>()\nreturn a[i].n",
        "let z=a\nreturn a[i].n", "let z=a\nreturn z[i].n",
        "var c=Array<B>()\nif c[i].n{return a[i].n}\nreturn 0",
        "if i==0{var c=Array<B>()\nif c[i].n{return 1}}\nreturn c[i].n",
        "a=Array<A>()\nreturn a[i].n", "a=Array<B>()\nreturn a[i].n",
        "return a[ghost()].n", "ghost()\nreturn a[i].bad",
        "return f(i,b)+a[i].n", "var x=a[i]\nreturn x.n()",
    ):
        yield PAIR + f"fn f(i:usize,b:&Array<usize>)->i32{{var a=Array<A>()\n{body}}}"
    for ty in ("Array<A>", "&mut Array<A>", "&Array<A>"):
        yield PAIR + f"fn f(a:{ty})->i32{{var x=a[0]\nreturn x.n}}"
    yield PAIR + "fn f()->i32{var a:Array<A> = Array<A>()\nreturn a[0].n}"
    yield PAIR + "fn f()->i32{let a=Array<Array<A>>()\nreturn a[0][0].n}"
    yield "entity E{n:i32}\nfn f()->i32{var a=Array<E>()\nreturn a[0].n}"
    yield PAIR + "fn g()->Array<A>{return Array<A>()}\nfn f()->i32{let a=g()\nreturn a[0].n}"


def matrix():
    for head, source, copy, body, reverse in product(
        ("var a", "let a", "var a:Array<A>", "let a:Array<B>"),
        ("Array<A>()", "(Array<B>())", "Array<i32>()", "Array<Unknown>()"),
        ("let p=a[i]", "var p=(a)[i]", "var p:A=a[i]", "var p=other[i]"),
        ("return p.n", "return a[i].n", "return p.bad", "p.n=1\nreturn p.n",
         "return a[i].n()", "ghost()\nreturn p.n"),
        (True, False),
    ):
        fn = f"fn f(i:usize,other:&Array<A>)->i32{{{head} = {source}\n{copy}\n{body}}}\n"
        yield fn + PAIR if reverse else PAIR + fn


def wide(n):
    return (PAIR + "fn f()->i32{\nvar t:i32=0\n" +
            "".join(f"var a{i}=Array<A>()\nt=t+a{i}[0].n\n" for i in range(n)) +
            "return t\n}")


if __name__ == "__main__":
    profile_fields.main(value_fields, sys.modules[__name__])
