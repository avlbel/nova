"""Source oracle using only the ordinary Python types and the B0 restrictions."""

from itertools import product
import random

import headers_check
from subset import SCALARS


class Expected:
    def __init__(self, source):
        p = self.tree = headers_check.Observe(source, True).parse()
        self.sites = {p.items[h[0]][0]: h[0] for h in p.heads}
        self.slots = len(self.sites) + len(p.spans)
        self.types = []
        self.reason = ""
        self.status = 25
        for name in self.sites:
            self.at = self.sites[name]
            if name in p.entities:
                self.reason = "entity"
                return
        for name, members in p.records.items():
            self.at = self.sites[name]
            if not set(members.values()) <= SCALARS:
                self.reason = f"{name}: non-scalar field"
                return
        values = {t: (0, i) for i, t in enumerate(("i32", "usize", "bool"), 1)}
        for name in p.records:
            values[name] = (0, 5 + self.sites[name])
        params = dict(values, String=(0, 4))
        for t, (_, atom) in values.items():
            params["&Array<" + t + ">"] = (1, atom)
            params["&mut Array<" + t + ">"] = (2, atom)
        results = dict(values, void=(0, 0))
        for name, (site, args, result, _) in p.functions.items():
            self.at = self.sites[name]
            if not set(args.values()) <= params.keys() or result not in results:
                self.reason = f"{site}: signature of {name}"
                return
        returns = []
        for name in self.sites:
            if name in p.functions:
                _, fields, result, _ = p.functions[name]
            else:
                fields, result = p.records[name], "void"
            self.types.extend(params[t] for t in fields.values())
            returns.append(results[result])
        self.types.extend(returns)
        self.status, self.at = 0, len(p.original) - 1
        assert len(self.types) == self.slots


def cases():
    yield ""
    yield "fn f(){}"
    yield "struct T{}"
    yield "struct A{x:i32}\nstruct B{x:i32}\nfn f(a:A) -> B {return a}"
    yield "fn f(x:&Array<i32>){x.push(0)}"
    yield "fn f(x:&mut Array<i32>){x.push(0)}"
    yield "fn f() { return nope }\nfn later(a:Array<bool>){}"
    yield "fn f(x: String)->String{return x}"
    yield "fn f(A: A) -> A {return A}\nstruct A{x:usize}"
    yield "fn f(x:&mut Array<B>,a:B)->B{return a}\nstruct B{k:bool}"
    yield "fn f(a:Unknown){}\nstruct U{ x: String }\nentity R{key:usize}"
    yield "fn f(a:Unknown){}\nstruct U{ x: String }"
    yield "fn f(a:f) {}"
    yield "fn f(a: int) -> int { return a }\nstruct int{x:i32}"
    yield "fn f(x: &Array<int>) {}\nstruct int{}"
    yield "fn f(a: int[1..3]) {}\nstruct int{}"
    yield "fn f(x: &Array<Missing>){}"
    yield "fn f(){var x = Pool<i32>()}"
    yield "fn f(x:&mut Array<usize>){x.truncate(0)}"
    yield "struct R {a:i32\nb:bool}\nfn f(x:R)->R{return x}\nstruct S{}"
    yield 'fn g(){let x="é"}\r\nfn f(x: & mut Array < X >){}\r\nstruct X{}'


def variants():
    for prefix, mid, t in product(
        ("", "&", "&mut ", "& &", "&mut &mut "),
        ("", "Array", "Pool", "Store", "Link", "Array<Array"),
        ("i32", "usize", "bool", "String", "T", "S", "Missing", "f", "T?", "int[1..3]"),
    ):
        ty = prefix + (mid + "<" + t + ">" * (mid.count("<") + 1) if mid else t)
        for decl in (f"fn f(a:{ty}){{}}", f"fn f()->{ty}{{}}", f"struct U{{a:{ty}}}"):
            yield "struct T{x:i32}\n" + decl + "\nstruct S{x:i32}"


def generated(n, seed):
    rng = random.Random(seed)
    basic = ["usize", "bool", "i32", "A", "B", "int"]
    params = (
        basic
        + ["String"]
        + [p + "Array<" + t + ">" for t in basic for p in ("&", "&mut ")]
    )
    extra = ["Missing", "A?", "&String", "&Array<String>", "&B", "int[0..9]"]
    for i in range(n):
        docs = ["struct A{x:i32}", "struct B{x:i32}", "struct int{}"]
        for j in range(rng.randrange(1, 7)):
            choices = params + (extra if i % 2 else [])
            args = ",".join(
                f"p{k}:" + rng.choice(choices) for k in range(rng.randrange(6))
            )
            result = rng.choice(basic + [""] * 4)
            end = "->" + result if result else ""
            docs.append(f"fn f{j}({args}){end}{{}}")
        rng.shuffle(docs)
        yield "\n".join(docs)
