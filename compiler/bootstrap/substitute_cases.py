"""Labels for two functions, one direct call, no admission changes."""

from itertools import product
import json
from pathlib import Path


def frozen():
    path = Path(__file__).with_name("call-roots.jsonl")
    for line in path.read_text().splitlines():
        row = json.loads(line)
        names = "gf" if row["first"] == "g" else "fg"
        d = row["expected"]
        if "code" in d:
            answer = d["code"], d["pos"], d["message"], tuple(d["related"])
        else:
            answer = "ok", tuple(d["returns_ref_from"])
        yield "\n".join(row[k] for k in names), answer


def matrix():
    # The value condition is interleaved with two reference arguments.
    # In each function z and a refer to different declarations.
    for atom, swap, indirect, order, mode, left, right, flag in product(
        ("i32", "bool"), (False, True), (False, True), ("zka", "kaz", "azk"),
        ("z", "a", "za", "zz"), "zaxw", "zaxw", ("true", "b", "n"),
    ):
        other = "bool" if atom == "i32" else "i32"
        literal = "1" if atom == "i32" else "false"
        params = ",".join("k:bool" if p == "k" else f"{p}:&{atom}" for p in order)
        body = "return " + mode[0]
        if len(mode) == 2:
            body = "if k{" + body + "}else{return " + mode[1] + "}"
        leaf = f"fn source({params})->&{atom}" + "{" + body + "}"
        args = {"z": left, "a": right, "k": flag}
        prefix = "let tmp=" if indirect else "return "
        line = prefix + "source("
        error = None
        for p in order:
            value = args[p]
            if error is None and value in ("w", "n"):
                msg = "expected bool, got i32" if value == "n" else f"expected &{atom}, got &{other}"
                error = "E_TYPE", f"{4 + int(swap)}:{len(line) + 1}", msg, ()
            line += value + ","
        lines = [
            f"fn use(z:&{atom},a:&{atom},b:bool,w:&{other},n:i32)->&{atom}" + "{",
            f"let v={literal}", "let x=&v", line[:-1] + ")",
        ]
        if indirect:
            lines.append("return tmp")
        caller = "\n".join(lines) + "}"
        roots = {args[p] for p in mode}
        if "x" in roots:
            answer = "E_ESCAPE", f"{len(lines) + int(swap)}:1", "reference escapes local storage", ()
        else:
            answer = "ok", tuple(sorted(roots))
        yield "\n".join([leaf, caller] if swap else [caller, leaf]), error or answer


def excluded():
    leaf = "fn get(z:&i32,y:&i32)->&i32{return z}"
    for expr in ("missing(a,b)", "get(a)", "get()", "get(a,b,a)", "get(a,undef)",
                 "get(get(a,b),b)", "get(a,b)\nreturn a", "caller(a,b)", "get(a,&b)"):
        yield leaf + "\nfn caller(a:&i32,b:&i32)->&i32{return " + expr + "}"
    for body in ("", "return", "let x=get(a,b)\nreturn a", "let x=get(a,b)\nreturn get(x,b)",
                 "let a=b\nreturn get(a,b)", "if true{return get(a,b)}", "return get(a,b"):
        yield leaf + "\nfn caller(a:&i32,b:&i32)->&i32{" + body + "}"
    for body in ("return", "return a", "return q", "return get(z,y)", "if true{return z}",
                 "let x=1\nreturn &x", "return y\nreturn z"):
        yield "fn get(z:&i32,y:&i32)->&i32{" + body + "}\nfn caller(a:&i32,b:&i32)->&i32{return get(a,b)}"
    yield ""
    yield leaf
    yield leaf + "\nfn h(){}\nfn caller(a:&i32,b:&i32)->&i32{return get(a,b)}"


def widths():
    # The function identifier is also a parameter in the caller's local scope.
    # A direct call and an argument with the same spelling bind differently.
    for width in (1, 2, 5, 64):
        fields = ",".join(f"v{i}:&i32" for i in range(width))
        for index in range(width):
            leaf = f"fn pick({fields})->&i32" + "{return v" + str(index) + "}"
            args = ["a"] * width
            args[index] = "pick"
            main = "fn outer(a:&i32,pick:&i32)->&i32{return pick(" + ",".join(args) + ")}"
            yield leaf + "\n" + main, ("ok", ("pick",))
