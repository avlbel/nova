"""Independent labels for choosing a shared record parameter across branches."""

from itertools import product
from pathlib import Path

HERE = Path(__file__).parent
OK = ("ok", ("a", "z"))
LEAVES = ("", "a", "z", "copy")


def render(tree, tail, order, name):
    decl = "struct " + name + "{\nid:i32\nsize:usize\nmarked:bool\n}"
    other = "struct OtherFlag{ok:bool}"
    params = f"z:&{name},flag:bool,a:&{name}"
    fn = f"fn select({params})->&{name}" + "{"
    lines = []
    if order:
        lines.extend([decl, other] if order == 2 else [other])
    at = sum(1 + x.count("\n") for x in lines) + 1
    lines.extend([fn, "let copy=z", "let b=flag"])
    leaves = []

    def emit(node):
        if isinstance(node, tuple):
            test, left, right = node
            lines.append("if " + test + "{")
            emit(left)
            lines.append("}else{")
            emit(right)
            lines.append("}")
        else:
            leaves.append(node)
            if node:
                lines.append("return " + node)

    emit(tree)
    line = len("\n".join(lines).splitlines()) + 1
    if tail:
        lines.append("return " + tail)
    lines.append("}")
    if not order:
        lines.append(other)
    if order < 2:
        lines.append(decl)
    if tail and "" not in leaves:
        answer = "E_TYPE", f"{line}:1", "unreachable statement", ()
    elif not tail and "" in leaves:
        answer = "E_TYPE", f"{at}:1", "missing return", ()
    else:
        roots = {"z" if n == "copy" else n for n in [*leaves, tail] if n}
        answer = "ok", tuple(sorted(roots))
    return "\n".join(lines), answer


def matrix():
    for order, name, test, left, right, tail in product(
        range(3), ("T", "Data_4"), ("true", "false", "b", "flag"), LEAVES, LEAVES, LEAVES
    ):
        yield render((test, left, right), tail, order, name)
    for a, b, c, d, tail in product(LEAVES, repeat=5):
        for tree in (
            ("flag", ("true", ("b", a, b), c), d),
            ("b", ("false", a, b), ("true", c, d)),
            ("false", a, ("b", b, ("flag", c, d))),
        ):
            yield render(tree, tail, 1, "Bucket")


def directed():
    yield (HERE.parent / "examples/v01/choose.nova").read_text(), ("ok", ("a", "b"))
    decl = "struct T{id:i32}\n"
    head = decl + "fn f(z:&T,a:&T,k:bool)->&T{\n"
    yield head + "if k{return a}\nreturn z}", OK
    yield head + "if false{return z}else{return a}}", OK
    yield head + "if k{let c=a\nreturn c}else{let c=z\nreturn c}}", OK
    yield head + "if k{}\nif true{return a}\nreturn a}", ("ok", ("a",))
    yield head + "if k{return a\nreturn z}else{return z\nreturn z}\nreturn z}", (
        "E_TYPE", "4:1", "unreachable statement", ())
    yield head + "return a\nif k{return z\nreturn z}}", (
        "E_TYPE", "4:1", "unreachable statement", ())
    yield head + "if k{return z\nlet c=z}}", ("E_TYPE", "4:1", "unreachable statement", ())
    yield head + "}", ("E_TYPE", "2:1", "missing return", ())
    yield "fn f(id:&T)->&T{return id}\nstruct T{}", ("ok", ("id",))
    yield "struct T{a:bool}\nfn T2(T:&T)->&T{return T}", ("ok", ("T",))


def excluded():
    for body in ("return k", "return", "return c", "let z=a\nreturn z", "var b=z\nreturn b",
                 "let t:&T=z\nreturn t", "if a{return z}\nreturn a", "return z.id",
                 "if true{let c=z}\nreturn c", "z=a\nreturn a", "return &a", "return f(z,a,k)",
                 "return z\nreturn missing", "if k{return a", "loop{break}\nreturn a"):
        yield "struct T{id:i32}\nfn f(z:&T,a:&T,k:bool)->&T{" + body + "}"
    for record in ("", "struct U{id:i32}", "entity T{key:usize}", "struct T{a:T}",
                   "struct T{next:&T}", "struct T{id:i32}\nstruct U{bad:Missing}",
                   "struct T{a:bool}\nfn second(){}"):
        yield record + "\nfn f(z:&T)->&T{return z}"
    for fn in ("fn f(p:&U)->&T{return p}", "fn f(p:&mut T)->&T{return p}",
               "fn f(p:&T)->&U{return p}", "fn f(p:T)->&T{return &p}",
               "fn f(p:&T,a:&U)->&T{return p}", "fn f(p:&T)->&mut T{return p}"):
        yield "struct T{id:i32}\nstruct U{id:i32}\n" + fn
    yield ""
