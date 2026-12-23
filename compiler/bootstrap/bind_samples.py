"""Each generated input is syntactically complete. Some deliberately fail typing."""

import random
from names_check import collision


def directed():
    yield ""
    yield "// comment with no declarations\n"
    yield "struct R { x: usize }"
    yield "fn f(){}"
    yield "fn f(x:i32){}\nfn g(){return x}"
    yield "fn f(x:i32){}\nfn g(x:i32){return x}"
    yield "fn first(last:usize)->usize { return last + last() }\nfn last()->usize {return 1}"
    yield "fn f(f:usize){ let f = f()\nlet x = f }"
    yield "fn f(a:usize){let a = missing}"
    yield "fn f(x:&mut Array<usize>){x[bad] = missing}"
    yield "fn f(){ g(wrong) }\nfn g(t:usize){let x = absent}"
    yield "fn f(){((absent))(wrong)}"
    yield "fn f(){return g((g),g((g),(g)))}"
    yield "fn f(i: usize){ let x = Array<i32>()\nx.push(i)\nlet y = x[i] }"
    yield "fn f(x: String) {let y = x.slice_bytes(0,x.byte_len).byte(0)}"
    yield "fn f(){let x = x\nreturn x}"
    yield "fn f(){if true {let x = 1} else {let x = 2}\nlet x = 3}"
    yield "fn f(){if true {let x = 1}\nlet y = x}"
    yield "fn f(x:usize){while x>0 {let a = x\nloop {let b = a\nbreak}\nlet b = x\nbreak}\nlet a = x}"
    yield "fn f(x:usize){ if x==0 {} else { let z = x }\n let z = x }"
    yield "fn f(x:usize){ if x==0 { let z=x } else {let z = z}\n return z}"
    yield "struct R { x:usize }\nfn f(R:usize,x:usize){let a=R{x:x}\nlet b=a.x\nlet c=R()}"
    yield 'fn f(x:usize){ let s = "🙂"\r\n let a = x // я\r\n return a }'
    yield "fn f(){if let x = y { return x } }"
    yield "fn f(y: i32){while let z = y {break}}"
    a, b = collision()
    yield f"fn f({a}:usize,{b}:usize){{let p={a}+{b}\nreturn p}}"


def generated(count, seed):
    rng = random.Random(seed)
    choose = rng.choice

    def name():
        return choose("x y z a b k aux f g flag later".split())

    def value():
        return choose(
            [
                name(),
                "1",
                name() + "." + name(),
                name() + "(" + name() + ")",
                "(" + name() + ")(" + name() + ",(" + name() + "))",
                name() + "[" + name() + "]",
                name() + " + " + name(),
                "R { x: " + name() + ", y: " + name() + " }",
                name() + ".push(" + name() + ")",
            ]
        )

    def block(depth):
        pieces = []
        for _ in range(rng.randrange(1, 5)):
            kind = rng.randrange(10)
            if depth and kind == 0:
                pieces.append(
                    "if "
                    + name()
                    + " "
                    + block(depth - 1)
                    + " else "
                    + block(depth - 1)
                )
            elif depth and kind == 1:
                pieces.append("while " + name() + " " + block(depth - 1))
            elif kind in (2, 3):
                pieces.append(name() + "[" + name() + "] = " + value())
            elif kind == 4:
                pieces.append("return " + value())
            else:
                pieces.append(choose(("var ", "let ")) + name() + " = " + value())
        return "{\n" + "\n".join(pieces) + "\n}"

    for _ in range(count):
        yield (
            "struct R {x:usize\ny:usize}\nfn f(x:usize,y:usize)"
            + block(rng.randrange(5))
            + "\nfn g(f:usize)"
            + block(1)
        )


def deep(n):
    left = "if flag { let value = x\n"
    source = (
        "fn f(flag:bool,x:usize) {\n"
        + left
        + "loop {\n" * n
        + "return value\n"
        + "}\n" * n
        + "} else {let value = x}\nreturn value\n}"
    )
    return source
