"""Independent syntax-walk dependencies and an iterator-based DFS for long chains."""

from itertools import product
import random

import headers_check
from syntax01 import Node
from bind_ref import Outside


def dependencies(x):
    if isinstance(x, Node):
        if x.op == "bind":
            raise Outside(x.pos)
        if x.op == "call" and x.args[0].op == "id":
            yield x.args[0].args[0]
        yield from dependencies(x.args)
    elif isinstance(x, (tuple, list)):
        for y in x:
            yield from dependencies(y)


class Schedule:
    def __init__(self, source):
        p = headers_check.Observe(source, True).parse()
        self.items = p.original
        self.names = {p.items[h[0]][0]: h[0] for h in p.heads}
        indices = {k: i for i, k in enumerate(self.names)}
        graph = {}
        self.starts = []
        self.edges = []
        for k in self.names:
            start = len(self.edges)
            if k in p.functions:
                calls = [f for f in dependencies(p.functions[k][3]) if f in p.functions]
                graph[k] = sorted(set(calls))
                self.edges.extend(indices[dep] for dep in sorted(calls))
            self.starts.append((start, len(self.edges)))
        self.events = list(self.walk(graph))
        self.functions = len(graph)
        self.distinct = sum(map(len, graph.values()))

    def walk(self, graph):
        finished = set()
        active = set()
        for root in graph:
            if root in finished:
                continue
            stack = [(root, iter(graph[root]))]
            active.add(root)
            yield (1, self.names[root])
            while stack:
                k, neighbors = stack[-1]
                child = next(neighbors, None)
                if child is None:
                    stack.pop()
                    active.remove(k)
                    finished.add(k)
                    yield (2, self.names[k])
                elif child in active:
                    yield (3, self.names[child])
                    return
                elif child not in finished:
                    stack.append((child, iter(graph[child])))
                    active.add(child)
                    yield (1, self.names[child])


def tricky():
    yield ""
    yield "struct R { x:bool }"
    yield "fn f(){return}"
    yield "fn f(){f()}"
    yield "fn f(){g()}\nfn g(){f()}"
    yield "fn g(a:usize){let f=2\nlet k=f+1}\nfn f(){g(2)}"
    yield "fn g(f:usize){let k=f+f()}\nfn f()->usize{return 42}"
    yield 'fn f(s:String){let b=s.byte(0)}\nfn byte(){f("hi")}'
    yield "fn f(){(g)()}\nstruct R{x:i32}\nfn g(){}"
    yield "fn z(){b()\na()\nb()}\nfn b(){z()}\nfn a(){let x=missing}"
    yield "fn z(t:Missing){z(t)}"
    yield "fn z(){absent()}\nfn loopback(){loopback()}"
    yield "fn f(){g(absent())}\nfn g(){}"
    yield "fn a(){b()}\nfn b(){if false { a() }}"
    yield "fn f(x:usize){let x=0\nf(x)}"
    yield "fn g(){f()}\nfn f(){let x=bad}\nfn z(){g()}"
    yield "fn a(){let x=missing\nb()}\nfn b(){a()}"
    yield "fn f(){let x=R{a:g()}}\nstruct R {a:i32}\nfn g()->i32{return 0}"
    yield "fn f(){let z=g().x}\nfn g()->R{return R{x:2}}\nstruct R{x:i32}"
    yield 'fn g(){let x="é🙂"\r\nf()}\r\nfn f(){g()}'
    yield "fn f(){let x=bad\nlet a:u=oops}"
    yield "fn g(){a()}\nfn a(){if true {b()} else {c()}}\nfn c(){g()}\nfn b(){g()}"
    yield "fn t(){if let x = none {t()}}"


def make(names, adj):
    return "\n".join(
        "fn " + n + "(){\n" + "".join(names[i] + "()\n" for i in row) + "}"
        for n, row in zip(names, adj, strict=True)
    )


def exhaustive():
    for n in (1, 2, 3):
        names = ["t", "T", "t0"][:n]
        for bits in product((0, 1), repeat=n * n):
            yield make(
                names,
                [[j for j in reversed(range(n)) if bits[i * n + j]] for i in range(n)],
            )


def generated(count, seed):
    rng = random.Random(seed)
    names = [
        "z",
        "a",
        "b",
        "a0",
        "a01",
        "a1",
        "A",
        "Z",
        "x_",
        "_",
        "_x",
        "x",
        "x0",
        "c",
        "t",
    ]
    for i in range(count):
        n = rng.randrange(2, len(names) + 1)
        keys = rng.sample(names, n)
        rank = list(range(n))
        rng.shuffle(rank)
        rows = [
            [
                v
                for v in rng.choices(range(n), k=rng.randrange(9))
                if i % 2 or rank[v] > rank[j]
            ]
            for j in range(n)
        ]
        yield make(keys, rows)


def long_chain(n, cycle):
    keys = ["job" + str(i) for i in range(n)]
    return make(keys, [[i + 1] for i in range(n - 1)] + [[n // 2] if cycle else []])


def fan(n):
    keys = ["work_" + str(i) for i in range(n)]
    indices = list(range(1, n)) * 2
    random.Random(2465).shuffle(indices)
    return make(keys, [indices] + [[] for _ in range(1, n)])
