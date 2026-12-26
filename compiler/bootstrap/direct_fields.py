"""Independent AST model for one copy of a record literal or a direct call."""

from itertools import product
import sys

import direct_patch
import member_coverage
import profile_fields
import record_fields

HEAD = record_fields.PAIR + "fn make()->A{return A{n:1}}\n"
TWO = HEAD + """fn f()->i32{
 let x=make()
 let y=B{n:true}
 var b=y
 var a=x
 if b.n{return a.n}
 return 0
}"""
ADDED, FILES, CASES = 0, 0, 1152


class Reference(record_fields.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.before = self.targets.copy()
        self.fields, self.origins = {}, {}
        kinds, values = member_coverage.initializers(self)
        owners = {self.items[at][0]: {self.items[i][0]: i+1 for i, _, _ in self.tree.spans[lo:hi]}
                  for at, lo, hi, _, body, _ in self.tree.heads
                  if not body and self.items[at][0] not in self.entities}
        for use, word in self.reads:
            dest = self.before[use] - 1
            if (kinds.get(dest) not in ("let/id", "var/id")
                    or self.roles[dest] != "decl" or use in self.methods):
                continue
            src = self.before[self.indices[values[dest].pos]] - 1
            if src not in values or self.roles[src] != "decl":
                continue
            if kinds[src] == "let/record":
                owner = values[src].args[0]
            elif kinds[src] == "let/call":
                callee = values[src].args[0]
                if callee.op != "id" or callee.args[0] not in self.tree.functions:
                    continue
                owner = self.tree.functions[callee.args[0]][2]
            else:
                continue
            if owner not in owners:
                continue
            i = use + 1
            while self.items[i][0] == ")":
                i += 1
            assert self.items[i][0] == "." and self.items[i + 1][0] == word
            assert not self.before[i + 1]
            self.origins[i + 1] = "literal" if kinds[src] == "let/record" else "call"
            self.fields[i + 1] = self.targets[i + 1] = owners[owner].get(word, 0)


def program():
    return direct_patch.program()


def directed():
    yield TWO
    for body in (
        "let x=make()\nvar y=x\ny.n=2\nreturn x.n+y.n",
        "let x=make()\nvar y=((x))\ny=A{n:7}\nreturn ((y)).n",
        "let x=make()\nlet y=x\nreturn y.missing",
        "let x=make()\nlet y=x\nreturn y.n()",
        "let x=make()\nlet y=x\ny.n=0\nreturn 0",
        "let x=make()\nlet y=x\nvar z=y\nreturn z.n",
        "let x=A{n:1}\nlet y=x\nlet z=y\nreturn z.n",
        "let x=make()\nvar y=x\ny=B{n:false}\nreturn y.n",
        "let x=A{n:true}\nvar y=x\nreturn y.n",
        "let x=A{n:1,n:2}\nvar y=x\nreturn y.n",
        "let x=make()\nlet x=B{n:true}\nvar y=x\nreturn y.n",
        "let x=make()\nif b{let x=B{n:true}\nlet y=x\nif y.n{return 0}}\nlet y=x\nreturn y.n",
        "let x=make()\nif b{var y=x\nreturn y.n}\nreturn y.n",
        "let make=B{n:true}\nlet x=make()\nlet y=x\nreturn y.n",
        "let x=make()\nlet y=x\nreturn f(b)+y.n",
        "ghost()\nlet x=make()\nvar y=x\nreturn y.n",
        "let x=make(ghost())\nvar y=x\nreturn y.n",
        "let x=missing()\nvar y=x\nreturn y.n",
        "let x=make()()\nlet y=x\nreturn y.n",
        "let x=Ghost{n:0}\nvar y=x\nreturn y.n",
        "var x=make()\nvar y=x\nreturn y.n",
        "var x=A{n:1}\nvar y=x\nreturn y.n",
        "let x:A=make()\nlet y=x\nreturn y.n",
        "let x=make()\nlet y:A=x\nreturn y.n",
    ):
        yield f"fn f(b:bool)->i32{{{body}}}\n" + HEAD
    yield HEAD + "fn f(a:Array<A>)->i32{let x=make()\nlet y=x\nlet z=a\nreturn y.n+a[0].n}"
    yield HEAD + "fn read(a:&A)->&A{return a}\nfn g(a:&A)->i32{let x=read(a)\nlet y=x\nreturn y.n}"
    yield HEAD + "fn f(a:&Pool<A>,k:Link<A>)->i32{let x=a.get(k)\nlet y=x\nreturn y.n}"
    yield HEAD + "fn f(a:&mut Pool<A>,k:Link<A>)->i32{let x=a.get_mut(k)\nlet y=x\nreturn y.n}"
    entity = "entity E{key:usize\nn:i32}\n"
    yield entity + "fn f(s:&Store<E>,h:E?)->i32{let x=s.read(h)\nlet y=x\nreturn y.n}"
    yield entity + "fn f()->i32{let x=E{key:0,n:2}\nlet y=x\nreturn y.n}"
    yield entity + "fn make()->E{return E{key:0,n:2}}\nfn f()->i32{let x=make()\nlet y=x\nreturn y.n}"


def matrix():
    for source, head, copy, body, reverse in product(
        ("make()", "(make)()", "make(ghost())", "unknown()", "A{n:7}", "B{n:true}",
         "A{n:ghost()}", "A{bad:1}"),
        ("let x", "var x", "let x:A"),
        ("let y=x", "var y=((x))", "var y:A=x", "let y:B=x"),
        ("return y.n", "return y.bad", "return y.n()", "y.n=1\nreturn y.n",
         "y=make()\nreturn y.n", "ghost()\nreturn y.n"),
        (True, False),
    ):
        fn = f"fn f()->i32{{{head}={source}\n{copy}\n{body}}}\n"
        yield fn + HEAD if reverse else HEAD + fn


def wide(n):
    return (HEAD + "fn f()->i32{\nvar t:i32=0\n" +
            "".join(f"let x{i}=make()\nvar y{i}=x{i}\nt=t+y{i}.n\n" for i in range(n)) +
            "return t\n}")


if __name__ == "__main__":
    profile_fields.main(record_fields, sys.modules[__name__])
