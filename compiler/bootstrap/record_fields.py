"""Model a direct record literal and one copy of a known indexed let."""

from itertools import product
import sys

import emit_check
import member_coverage
import method_fields
import record_patch
import profile_fields

PAIR = "struct A{n:i32}\nstruct B{n:bool}\n"
TWO = PAIR + """fn f(a:&Array<A>)->i32{
 let x=a[0]
 var y=x
 var z=B{n:true}
 if z.n{return y.n}
 return 0
}"""
ADDED, FILES, CASES = 0, 0, 672


class Reference(method_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields, self.origins = {}, {}
        kinds, values = member_coverage.initializers(self)
        arrays = member_coverage.parameters(self)
        for decl, value in values.items():
            if kinds[decl] in ("let/init", "var/init") and self.roles[decl] == "decl":
                arrays[decl] = value.args[0]
        owners = {self.items[at][0]: {self.items[i][0]: i+1 for i, _, _ in self.tree.spans[lo:hi]}
                  for at, lo, hi, _, body, _ in self.tree.heads
                  if not body and self.items[at][0] not in self.entities}

        for use, word in self.reads:
            decl = self.before[use] - 1
            if decl not in kinds or self.roles[decl] != "decl" or use in self.methods:
                continue
            if kinds[decl] in ("let/record", "var/record"):
                owner, origin = values[decl].args[0], "literal"
            elif kinds[decl] in ("let/id", "var/id"):
                prev = self.before[self.indices[values[decl].pos]] - 1
                if kinds.get(prev) != "let/index" or self.roles[prev] != "decl":
                    continue
                base = values[prev].args[0]
                if base.op != "id":
                    continue
                typ = arrays.get(self.before[self.indices[base.pos]] - 1, "")
                if not typ.startswith("Array<"):
                    continue
                owner, origin = typ[6:-1], "element"
            else:
                continue
            if owner not in owners:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == word
            assert not self.before[i + 1]
            self.origins[i + 1] = origin
            self.fields[i + 1] = self.targets[i + 1] = owners[owner].get(word, 0)


def program():
    return record_patch.program()


def generator(check):
    c = check("generator", [emit_check.program()])
    assert c["accepted_fields"] == c["resolved"] == 60


def directed():
    yield TWO
    for body in (
        "let p=A{n:2}\nreturn p.n", "var p=(A{n:1})\np.n=1\nreturn ((p)).n",
        "let p=B{n:true}\nif p.n{return 0}\nreturn 1",
        "let p=A{n:1}\np.n=0\nreturn 1", "var p=A{n:1}\np=B{n:true}\nreturn p.n",
        "let p=A{}\nreturn p.n", "let p=A{n:1,n:2}\nreturn p.n",
        "let p=A{other:1}\nreturn p.n", "let p=A{n:true}\nreturn p.n",
        "let p=Ghost{n:1}\nreturn p.n", "let p=A{n:1}\nreturn p.missing",
        "let p=A{n:2}\nreturn p.n()", "let p=A{n:ghost()}\nreturn p.n",
        "ghost()\nlet p=A{n:1}\nreturn p.missing", "let p=A{n:2}\nreturn f(a)+p.n",
        "let p:A=A{n:1}\nreturn p.n", "let p=A{n:1}\nlet q=p\nreturn q.n",
        "let p=a[0]\nlet q=p\nvar z=q\nreturn z.n",
        "var p=a[0]\nvar q=p\nreturn q.n", "let p=a[0]\nvar q=(p)\nq.n=0\nreturn q.n",
        "let p=a[0]\nvar q=p\nq=B{n:false}\nreturn q.n",
        "let p=a[0]\nlet q=p\nreturn q.n()", "let p=a[0]\nlet q=p\nreturn q.bad",
        "let p=a[0]\nlet p=A{n:1}\nreturn p.n",
        "let p=a[0]\nif p.n==1{let p=B{n:true}\nif p.n{return 0}}\nreturn p.n",
        "var b=Array<A>()\nlet p=b[0]\nlet q=p\nreturn q.n",
        "var b=Array<A>()\nlet c=b\nlet p=b[0]\nlet q=p\nreturn q.n",
        "var p=A{n:1}\nlet A=B{n:false}\nif A.n{return p.n}\nreturn 0",
    ):
        yield PAIR + f"fn f(a:&Array<A>)->i32{{{body}}}"
    yield "entity E{key:usize\nn:i32}\nfn f()->i32{let p=E{key:0,n:1}\nreturn p.n}"


def matrix():
    for source, head, body, reverse in product(
        ("A{n:1}", "B{n:true}", "A{bad:1}", "A{n:unknown()}", "x", "((x))", "missing"),
        ("let p", "var p", "let p:A", "var p:B"),
        ("return p.n", "return p.bad", "return p.n()", "p.n=1\nreturn p.n",
         "p=A{n:2}\nreturn p.n", "ghost()\nreturn p.n"),
        (True, False),
    ):
        for container in ("let x=a[0]", "var x=a[0]"):
            fn = f"fn f(a:&Array<A>)->i32{{{container}\n{head}={source}\n{body}}}\n"
            yield fn + PAIR if reverse else PAIR + fn


def wide(n):
    return (PAIR + "fn f()->i32{\nvar t:i32=0\n" +
            "".join(f"var a{i}=A{{n:1}}\nt=t+a{i}.n\n" for i in range(n)) +
            "return t\n}")


if __name__ == "__main__":
    profile_fields.main(method_fields, sys.modules[__name__])
