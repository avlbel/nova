"""Lexical oracle from the standard AST. No Nova statement or expression indices."""

import csv
from itertools import product
from pathlib import Path
import subprocess as sp

import bind_ref
from syntax01 import Node

HERE = Path(__file__).parent
SIX = (
    "compiler/examples/v01/entity.nova",
    "compiler/generalization/cache.nova",
    "compiler/generalization/tree.nova",
    "compiler/generalization/world.nova",
    "compiler/queue/entity/access/bind1.nova",
    "compiler/queue/entity/access/bind2.nova",
)


class Reference(bind_ref.Reference):
    def condition(self, env, x, fn):
        if isinstance(x, Node) and x.op == "binary" and x.args[0] == "&&":
            self.condition(env, x.args[1], fn)
            self.condition(env, x.args[2], fn)
        elif isinstance(x, Node) and x.op == "bind":
            name, init = x.args
            self.expression(env, init, fn)
            self.declare(env, self.indices[x.pos] + 1, name, "guard")
        else:
            # The original expression visitor rejects any remaining bind.
            self.expression(env, x, fn)

    def block(self, outer, statements, fn):
        env = outer.copy()
        for s in statements:
            if s.op in ("if", "while", "loop"):
                local = env.copy()
                self.condition(local, s.args[0], fn)
                self.block(local, s.args[1], fn)
                self.block(env, s.args[2], fn)
            elif s.op in ("let", "var"):
                self.expression(env, s.args[2], fn)
                self.declare(env, self.indices[s.pos] + 1, s.args[0], "decl")
            else:
                self.expression(env, s.args, fn)


def files():
    with (HERE / "diagnostic-results/refs-corpus.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({row["blob"] for row in rows}) == 120
    for row in rows:
        data = sp.check_output(["git", "cat-file", "blob", row["blob"]], cwd=HERE)
        assert len(data) == int(row["bytes"])
        yield row, data.decode()


PREFIX = """entity Job {
 key: usize
 cost: i32
 next: Job?
}
fn hit()->bool{return true}
fn f(jobs:&Store<Job>,h:Job?,flag:bool)->i32{
"""


def example(condition, body, other="", after="return 0", kind="if"):
    tail = ("else{\n" + other + "\n}") if other else ""
    return PREFIX + f"{kind} {condition}{{\n{body}\n}}{tail}\n{after}\n}}"


def directed():
    term = "let hit=jobs[h]"
    use = "return hit.cost"
    yield example(term, use)
    yield example(term, "", "let hit=1\nreturn hit")
    yield example(term, "", after="let hit=1\nreturn hit")
    yield example(term, "", other=use)
    yield example(term, "", after=use)
    yield example(term, "break", after=use, kind="while")
    yield example(term, "continue", kind="while")
    yield example(term + " && hit()", use)
    yield example(term + " && let v=jobs[hit.next]", "return v.cost")
    yield example("flag && " + term + " && hit.cost>0", use)
    yield example(term, "if let a=jobs[hit.next]{return a.cost}\nreturn hit.cost")
    yield example(term, "if let hit=jobs[hit.next]{}")
    yield example(term, "if let a=jobs[hit.next]{}else{return hit.cost}\nreturn a.cost")
    yield example("let hit=jobs[hit.next]", use)
    yield example("let jobs=missing", "return unknown")
    yield example("let hit=missing", "return unknown")
    yield example("let x=h", "")
    yield example("let x=h[absent]", "")
    yield example("let x=jobs[1]", "")
    yield example(term, "let hit=missing")
    yield example("let x=jobs[absent] && let x=jobs[h]", "")
    yield example("hit.cost>0 && " + term, use)
    yield example(term, "let q=hit\nif flag{let v=q}\nlet v=q\nreturn v.cost")
    yield ("// проверка 🙂\n" + example(term, use)).replace("\n", "\r\n")


def excluded():
    for clause in ("let x=jobs[h] || flag", "flag || let x=jobs[h]",
                   "let x=jobs[h] == true", "!let x=jobs[h]",
                   "let x=let y=jobs[h]", "let x=jobs[h] && !let y=jobs[h]"):
        for kind in ("if", "while"):
            yield example(clause, "return x.cost", kind=kind)


def matrix():
    first = ("", "flag && ", "hit() && ", "missing && ", "hit.cost>0 && ")
    init = ("jobs[h]", "jobs[absent]", "jobs[hit.next]", "h", "jobs[1]")
    more = ("", " && flag", " && hit.cost>0", " && let hit=jobs[h]",
            " && let next=jobs[hit.next]", " && hit()")
    body = ("", "return hit.cost", "return next.cost", "let hit=absent",
            "if let y=jobs[hit.next]{return y.cost}\nreturn hit.cost")
    for start, index, tail, branch in product(first, init, more, body):
        condition = start + "let hit=" + index + tail
        yield example(condition, branch, "let hit=1\nreturn hit")
        yield example(condition, branch, "return hit.cost")
        yield example(condition, branch, after="let hit=1\nreturn hit")
        yield example(condition, branch, after="return hit.cost", kind="while")


def deep(count, nested):
    # All variable uses after the condition see the first binding except the
    # last, which is deliberately outside its scope. Declarations are unique.
    terms = [f"let v{i}=jobs[h]" for i in range(count)]
    if nested:
        body = "".join(f"if {term}{{\n" for term in terms)
        body += "return v0\n" + "}\n" * count
    else:
        body = "if " + " && ".join(terms) + "{return v0}\n"
    return "fn f(jobs:i32,h:i32){\n" + body + "return v0\n}"
