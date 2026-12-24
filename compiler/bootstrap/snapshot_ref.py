"""Independent snapshot facts from the Python AST and copied lexical scopes."""

from itertools import product
from pathlib import Path
import re
import subprocess as sp

import guard_cases

HERE = Path(__file__).resolve().parent
BASE = "3275f58013b5f2ed8a5ef3a19d0df0c88fa38f16"


class Reference(guard_cases.Reference):
    def __init__(self, source):
        super().__init__(source)
        self.plain = self.targets.copy()
        self.entities = {self.items[i][0]: i + 1 for i, *_ in self.tree.heads
                         if self.items[i][0] in self.tree.entities}
        self.sites = {}
        for _, params, _, body in self.tree.functions.values():
            self.walk({k: self.store(t) for k, t in params.items()}, body)

    def store(self, t):
        m = re.fullmatch(r"(?:&(?:mut )?)?Store<([a-zA-Z_][a-zA-Z0-9_]*)>", t)
        return self.entities.get(m[1], 0) if m else 0

    def inferred(self, env, x):
        if x.op == "init":
            return self.store(x.args[0])
        if x.op == "call":
            callee = x.args[0]
            if callee.op == "id" and callee.args[0] in self.tree.functions:
                return self.store(self.tree.functions[callee.args[0]][2])
        if x.op == "unary" and x.args[0] in ("&", "&mut "):
            x = x.args[1]
        return env.get(x.args[0], 0) if x.op == "id" else 0

    def terms(self, env, x):
        if x.op == "binary" and x.args[0] == "&&":
            self.terms(env, x.args[1])
            self.terms(env, x.args[2])
        elif x.op == "bind":
            k, value = x.args
            i = self.indices[x.pos]
            assert self.items[i][0] == "let" and not self.targets[i]
            target = 0
            if k not in env and value.op == "index" and value.args[0].op == "id":
                target = env.get(value.args[0].args[0], 0)
            self.sites[i] = self.targets[i] = target
            env.setdefault(k, 0)  # a snapshot is a value, never a Store

    def walk(self, env, body):
        for s in body:
            if s.op in ("let", "var"):
                k, t, x = s.args
                env.setdefault(k, self.store(t) if t else self.inferred(env, x))
            elif s.op in ("if", "while", "loop"):
                cond, yes, no = s.args
                child = env.copy()
                if cond:
                    self.terms(child, cond)
                self.walk(child, yes)
                self.walk(env.copy(), no)


def files(base=BASE, count=123):
    paths = sp.check_output(["git", "ls-tree", "--full-tree", "-r", "--name-only", base], cwd=HERE, text=True)
    names = [name for name in paths.splitlines() if name.endswith(".nova")]
    assert len(names) == count
    for name in names:
        yield name, sp.check_output(["git", "show", f"{base}:{name}"], cwd=HERE).decode()


DECLS = """entity Job {
 key: usize
 cost: i32
}
entity Task {
 key: usize
 cost: i32
}
"""
FACTORY = """
fn make(n:usize)->Store<Job>{
 var jobs=Store<Job>(n)
 return jobs
}
"""
ARGS = "a:&Store<Job>,b:&mut Store<Task>,h:Job?,q:Task?,flag:bool"


def example(block, params=ARGS):
    return DECLS + f"fn f({params})->i32{{\n{block}\nreturn 0\n}}\n" + FACTORY


def directed():
    yield example("if let x=a[h] && let y=b[q]{return x.cost+y.cost}")
    yield example("if let x=(a)[h]{return x.cost}")
    yield example("if let x=(a[h]){return x.cost}")
    yield example("if let x=a[a.find(0)]{return x.cost}")
    yield example("if let x=a[none]{return x.cost}")
    yield example("if let x=a[h]{if let y=b[q]{return x.cost+y.cost}}")
    yield example("if let a=a[h]{return a.cost}")
    yield example("if let x=bad[h] && let x=b[missing]{return x.cost}")
    yield example("if let x=a[h] && let y=x[h]{return y.cost}")
    yield example("if flag{let s=a\nif let x=s[h]{return x.cost}}else{"
                  "let s=b\nif let x=s[q]{return x.cost}}")
    yield example("if let x=s[h]{}\nlet s=a\nif let x=s[h]{}")
    yield example("var s:Store<Job>=Store<Job>(2)\nif let x=s[h]{return x.cost}")
    yield example("var s:Store<Task>=Store<Job>(2)\nif let x=s[h]{return x.cost}")
    yield example("var s=Store<Job>(2)\nlet alias=&s\nif let x=alias[h]{return x.cost}")
    yield example("var s=Store<Job>(2)\nlet alias=&mut s\nwhile let x=alias[h]{return x.cost}")
    yield example("let make=b\nlet s=make(3)\nif let x=s[h]{return x.cost}")
    yield example("let s=make(3)\nlet t=s\nif let x=s[q]{return x.cost}")
    yield example("let s=make(3)\nlet t=s\nif let x=t[h]{return x.cost}")
    yield example("let s=missing(3)\nif let x=s[h]{return x.cost}")
    yield example("if let x=make(1)[h]{return x.cost}")
    yield example("if let x=a[h][q]{return x.cost}")
    yield example("if let x=a[h]{return x.cost}", "a:Store<Job>,h:Job?")
    yield example("if let x=a[h]{return x.cost}", "a:&mut Store<Job>,h:Job?")
    for ty in ("Store<Absent>", "Store<i32>", "Store<make>", "Store<Job?>",
               "Store<&Job>", "Store<Store<Job>>", "& &Store<Job>", "Array<Job>"):
        yield example("if let x=a[h]{return x.cost}", f"a:{ty},h:Job?")
    yield example("if let x=a[h]{return x.cost}").replace("entity Job", "struct Job")
    yield example("if let x=a[h]{return x.cost}", "a:&Store<Job>,h:Job?").replace(
        "entity Job", "entity Job_2").replace("Store<Job>", "Store<Job_2>")
    yield ("// проверка 🙂\n" + example("while let x=b[q]{return x.cost}")).replace("\n", "\r\n")
    yield "fn f(){loop{break}}"
    yield ""


def matrix():
    first = ("", "flag && ", "missing && ", "x.cost>0 && ")
    select = ("a", "b", "h", "unknown", "s", "(s)", "s.read(h)", "make(1)")
    handle = ("h", "q", "none", "flag", "missing", "a.find(0)")
    setup = ("let s=make(3)", "let s=b", "let s: &Store<Job>=a", "let s=h")
    more = ("", " && let y=b[q]", " && let x=b[q]", " && x.cost>0")
    for start, store, key, prefix, tail, kind in product(
        first, select, handle, setup, more, ("if", "while")
    ):
        yield example(f"{prefix}\n{kind} {start}let x={store}[{key}]{tail}{{return x.cost}}")


def chain(n):
    links = [f"let v{i}=v{i-1}" for i in range(1, n)]
    return example("\n".join(["let v0=a", *links, f"if let x=v{n-1}[h]{{return x.cost}}"]))


def deep(n, nested):
    return DECLS + guard_cases.deep(n, nested).replace("jobs:i32,h:i32", "jobs:&Store<Job>,h:Job?")
