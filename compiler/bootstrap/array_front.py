"""Directed static tests for two extended B4 kits built with --with-series."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from subset import Compiler, Error


HELPERS = """// Проверка получателя
struct Cell{v:usize}
fn take(a:&mut Array<usize>,v:usize)->usize{return v}
fn get(a:&Array<usize>,v:usize)->usize{return v}
fn change(a:&mut Array<usize>)->usize{a.push(0)
return a.len}
fn read(a:&Array<usize>)->usize{return a.len}
fn zero(){}
fn pick(test:bool)->usize{if test{return 1}
return 0}
"""
PARAMS = "x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>,n:usize,i:i32"
SHARED = PARAMS.replace("x:&mut ", "x:&")
OWNER = "var x=Array<usize>()\n"
SITES = re.compile(rb'"(remove|truncate)","([0-9]+:[0-9]+)"')
CODES = {"body": "B4_PROFILE", "signature": "B4_PROFILE", "overlap": "B4_BORROW",
         "name": "E_SYNTAX", "right_paren": "E_SYNTAX"}


@dataclass(frozen=True)
class Case:
    group: str
    marked: str
    python: str = ""
    after: str = ""
    before: str = "body"


# @ marks the first Python error. ~ marks B4's first error when different.
# Profile refusals point to the function name, even for correct Nova.
def cases():
    for method in ("remove", "truncate", "push"):
        yield from examples(method)


def examples(method):
    def row(group, body, py="", after="", before="body", *, args=PARAMS, extra=""):
        text = HELPERS + extra + "fn test(" + args + "){\n\t" + body + "\n}\n"
        return Case(group, text.replace("#", method).replace("\n", "\r\n"), py, after, before)

    if method == "push":
        # Run the same known position differences on the existing push in A and B.
        for _, arg in DIFFERENT_SITES:
            yield row("push-site", "x.push(" + arg + ")", "E_BORROW", "overlap", "overlap")
        for elem, arg in (("i32", "-1"), ("bool", "true"), ("Cell", "Cell{v:0}")):
            yield row("control", "x.push(" + arg + ")", "", "", "", args=f"x:&mut Array<{elem}>")
        return

    for value in ("0", "18446744073709551615", "x.len", "x[0]", "y[x[n]]",
                  "read(&x)", "get(&x,read(&(x)))", "change(&mut y)+change(&mut y)",
                  "take(&mut y,read(&x))+read(&y)", "pick(true || change(&mut y)>0)",
                  "n+1", "n/0", "1 // аргумент\n\t+2"):
        yield row("argument", "x.#(" + value + ")")
    for form in ("(x).#((0))", "(((x))).#(x.len)", "(x.#)(0)", "((x.#(0)))",
                 "((x).#)((read)((&x)))", "x.#(change((&mut (y))))"):
        yield row("parentheses", form)
    yield row("field", "x.#(y[0].v)", args="x:&mut Array<usize>,y:&Array<Cell>")
    yield row("names", "x.#(#(n))", extra="fn #(a:usize)->usize{return a}\n")
    yield row("names", "x.#(0)\nx.push(0)\nx.#(x.len)")
    yield row("local", OWNER + "x.#(0)", args="")
    yield row("local", OWNER + "x.push(0)\n(x).#(read(&x))", args="")
    yield row("loop", "while true {\n" + OWNER + "x.push(0)\nx.#(0)\n"
              "if n==0 {break}\nif n==1 {continue}\nreturn\n}", args="n:usize")
    yield row("reborrow", "x.#(0)", args="x:&mut Array<usize>",
              extra="fn pass(a:&mut Array<usize>){test(&mut a)\ntest(&mut a)}\n")

    # Each nested borrow ends before the next summand. A final exclusive
    # borrow of y is legal after a completed take, get or index.
    for direct, nested, reverse in product(
            ("read(&x)", "change(&mut y)", "change(@&mut x)"),
            ("take(&mut y,x.len)", "take(&mut y,@y.len)", "get(&y,change(@&mut y))",
             "y[change(@&mut y)]", "take(&mut y,take(&mut z,@z.len)+y.len)"),
            (False, True)):
        terms = (nested, direct) if reverse else (direct, nested)
        arg = "+".join((*terms, "change(&mut y)"))
        first, mark, rest = arg.partition("@")
        if mark:
            yield row("ordered", "x.#(" + first + mark + rest.replace("@", "") + ")",
                      "E_BORROW", "overlap")
        else:
            yield row("released", "x.#(" + arg + ")")
    for stmt in ("x.#(change(@&mut x))", "(x).#((change)((@&mut (x))))",
                 "if false {x.#(change(@&mut x))}",
                 "x.#(pick(false && change(@&mut x)>0))",
                 'x.#(pick("ёж" == "ёлка" && change(@&mut x)>0))',
                 "x.#(\n\t// ещё один заём\n\tchange(@&mut x))",
                 "x.#(take(&mut y,x.len+read(@&y)))",
                 "x.#(take(&mut y,(@y.len))+change(&mut x))"):
        yield row("overlap", stmt, "E_BORROW", "overlap")
    yield row("overlap", OWNER + "x.#(change(@&mut x))", "E_BORROW", "overlap", args="")

    for group, arg in DIFFERENT_SITES:
        yield row(group, "x.#(" + arg + ")", "E_BORROW", "overlap")

    for arg in ("@true", "@i", "@-1", "@-2147483648", '(@"ёж")', "n+@true",
                "@Cell{v:0}", "x[@i]", "take(&mut y,@true)"):
        yield row("type", "x.#(" + arg + ")", "E_TYPE", "type_mismatch")
    yield row("type", "x.#(@18446744073709551616)", "E_TYPE", "integer_literal")
    yield row("type", "x.#(@absent)", "E_TYPE", "unknown_variable")
    yield row("type", "x.#(0)\nlet k:usize=@true", "E_TYPE", "type_mismatch")
    for stmt in ("@x.#()", "@x.#(0,1)", "@x.#x(0)", "@x[0].#(0)", "@x.#(0).#(1)",
                 "@x.#(0)=0", "let r=@x.#(0)", "return @x.#(0)", "x[0]=@x.#(0)",
                 "x.#(@y.#(0))", "x.#(@zero())", "x.#(change(@&x))",
                 "x.#(@x[0][0])", "@absent.#(0)", "@i.#(0)"):
        yield row("form", stmt, "E_TYPE", "body")
    for stmt in ("@x.#(0)(1)", "@x.#()(1)", "@(x.#)(0)(1)", "@(x.#(0))(1)",
                 "x.#(@(0)(1))", "x.#(@absent(1))"):
        yield row("call", stmt, "E_UNKNOWN", "body")
    for stmt, reason in (("x.#(1,@)", "name"), ("x.#((1@,2))", "right_paren")):
        yield row("syntax", stmt, "E_SYNTAX", reason, reason)
    yield row("scope", "if true {@let x=0\nx.#(0)}", "E_TYPE", "shadow", "shadow")
    yield row("scope", "if true {" + OWNER + "}\n@x.#(0)", "E_TYPE", "body", args="")
    yield row("scope", "let x=Array<usize>()\n@x.#(0)", "E_MUT", "body", args="")
    yield row("scope", OWNER + "let r=x\n@x.#(0)", "E_MOVE", "body", args="")
    yield row("scope", "@x.#(0)", "E_MUT", "body", args=SHARED)
    for stmt in ("let r=&x\n@x.#(0)\nlet s=r.len", "let r=&x[0]\n@x.#(0)\nlet s=r",
                 "let r=&mut x\n@x.#(0)\nr.push(0)", "x.#(@x.#(0))"):
        yield row("unsupported", stmt, "E_BORROW", "body")

    # Correct Nova outside the scope of the extended kit.
    for elem in ("i32", "bool", "Cell", "String"):
        reason = "signature" if elem == "String" else "body"
        yield row("outside", "x.#(0)", "", reason, reason, args=f"x:&mut Array<{elem}>")
    for stmt in ("var x:Array<usize>=Array<usize>()\nx.#(0)",
                 OWNER + "var y=Array<usize>()\nx.#(0)",
                 "if true {" + OWNER + "x.#(0)} else {" + OWNER + "x.#(0)}"):
        yield row("outside", stmt, "", "body", args="")
    yield row("outside", "let r=&mut x\nr.#(0)", "", "body")

    for arg, code in (("@missing", "E_TYPE"), ("take(&mut y,@true)", "E_TYPE"),
                      ("@unknown(0)", "E_UNKNOWN")):
        yield row("mixed", "x.#(" + arg + "+change(~&mut x))", code, "overlap")
    yield row("mixed", "x.#(take(&mut y,@y.len)+~missing)", "E_BORROW", "unknown_variable")
    yield row("mixed", "x.#(take(&mut y,@y.len))", "E_BORROW", "body", args=SHARED)
    yield row("mixed", "x.#(@true)", "E_TYPE", "body", args=SHARED)
    yield row("mixed", "x.#(change(@&mut x)+missing)", "E_BORROW", "overlap")

    yield row("control", "#(n)", "", "", "", extra="fn #(a:usize)->usize{return a}\n")


# Python touches an indexed place after checking its index. B4 chooses
# by token number. For a parenthesized base Python points at the opening
# parenthesis of the projection and B4 at the id that carries the binding.
DIFFERENT_SITES = (
    ("base-site", "take(&mut y,@(~y).len)+change(&mut x)"),
    ("base-site", "take(&mut y,@((~y))[0])+change(&mut x)"),
    ("index-site", "take(&mut y,~y[change(@&mut x)])"),
    ("index-site", "take(&mut y,~y[change(@&mut y)])"),
    ("index-site", "take(&mut y,~y[take(&mut z,@z.len)])"),
    ("index-site", "take(&mut y,take(&mut z,~y[@z.len]))"),
)


def position(src, at):
    return f"{src.count(chr(10), 0, at) + 1}:{at - src.rfind(chr(10), 0, at)}"


def expected(case):
    src, marks = "", {}
    for char in case.marked:
        if char in "@~":
            assert char not in marks, case
            marks[char] = len(src)
        else:
            src += char
    assert ("@" in marks) == bool(case.python), case
    sites = []
    try:
        code = Compiler(src).build(library=True)
    except Error as err:
        assert case.python and (err.code, err.pos) == (
            case.python, position(src, marks["@"])), (case, str(err))
        assert case.before and case.after, case
    else:
        assert not case.python, case
        sites = SITES.findall(code.encode())

    def diagnostic(reason):
        if not reason:
            return b""
        if reason in ("signature", "body"):
            at = src.index("fn test(") + 3
        else:
            at = marks.get("~", marks["@"])
        token = re.match(r'[A-Za-z0-9_]+|"[^"]*"|.', src[at:])[0]
        start = len(src[:at].encode())
        data = dict(code=CODES.get(reason, "B4_CHECK"), reason=reason,
                    pos=position(src, at), span=[start, start + len(token.encode())])
        return json.dumps(data, separators=(",", ":")).encode() + b"\n"

    return src.encode(), diagnostic(case.before), diagnostic(case.after), sites


def single(kit, prefix, raw, error, sites):
    def run(*cmd):
        p = sp.run(cmd, input=raw, capture_output=True, timeout=15)
        assert (p.returncode, p.stderr) == (2 if error else 0, error), (
            cmd, raw, p.returncode, p.stderr, error)
        return p.stdout

    assert not run(kit / "check"), raw
    body = run(kit / "emit", "--diagnostics=json")
    assert bool(body) != bool(error), (raw, body)
    assert run("bash", kit / "c11.sh", "--diagnostics=json") == (
        b"" if error else prefix + body), raw
    if body:
        assert SITES.findall(body) == sites, (raw, sites, body)
        for _, pos in sites:
            assert re.search(rb'resize_frame\([^;]+,"' + pos + rb'"\);', body), (raw, pos)
    return body


def series(kit, paths, lines):
    def batch(indices):
        p = sp.run([kit / "check-series", *(paths[i] for i in indices)],
                   capture_output=True, timeout=30)
        reply = b"".join(lines[i] for i in indices)
        assert (p.returncode, p.stdout, p.stderr) == (0, reply, b""), (
            kit, indices, p.returncode, p.stdout, p.stderr, reply)

    for i in range(0, len(paths), 16):
        batch(range(i, min(i + 16, len(paths))))
    good = lines.index(b"0\n")
    bad = next(i for i, line in enumerate(lines) if line != b"0\n")
    conflict = next(i for i, line in enumerate(lines) if b"B4_BORROW" in line)
    for length in range(1, 17):
        batch(([bad, good, bad, conflict, 0, good] * 3)[:length])


def audit(a, b, root):
    prefixes = [(kit / "prefix.h").read_bytes() for kit in (a, b)]
    paths, lines, seen = [], ([], []), set()
    groups, py, old, new = (Counter() for _ in range(4))
    digest = sha256()
    for case in cases():
        raw, before, after, sites = expected(case)
        assert raw not in seen, case
        seen.add(raw)
        path = root / f"{len(paths)}.nova"
        path.write_bytes(raw)
        paths.append(path)
        ca = single(a, prefixes[0], raw, before, sites)
        cb = single(b, prefixes[1], raw, after, sites)
        assert not ca or ca == cb, (case, ca, cb)
        assert not cb or ca or sites, case
        lines[0].append(before or b"0\n")
        lines[1].append(after or b"0\n")
        groups[case.group] += 1
        py[case.python or "ok"] += 1
        old[case.before or "ok"] += 1
        new[case.after or "ok"] += 1
        for data in (raw, before, ca, after, cb):
            digest.update(sha256(data).digest())
    series(a, paths, lines[0])
    series(b, paths, lines[1])
    print("cases", len(paths), dict(groups))
    print("Python", dict(py))
    print("A", dict(old))
    print("B", dict(new))
    print("source, A error/C, B error/C", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("kit_a", type=Path)
    args.add_argument("kit_b", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.kit_a, options.kit_b, Path(work))
