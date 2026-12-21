"""Experimental, format-independent record demand IR over validated Nova.

A library producer writes a fresh local array through its last parameter.
The library is trusted to preserve all other behavior, including failures.
"""

from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import asdict, dataclass

from compiler01 import Compiler
from syntax01 import Node


@dataclass(frozen=True)
class Provider:
    record: str
    # Return ordinary Nova defining the requested symbol, or decline.
    emit: Callable[[str, frozenset[str]], str | None]


@dataclass(frozen=True)
class Op:
    kind: str
    site: str
    value: int
    source: int | None = None
    fields: tuple[str, ...] = ()


def solve(ops):
    """Propagate demand on each result back to every contributing source."""
    needs = defaultdict(set)
    edges = defaultdict(list)
    for op in ops:
        if op.source is not None:
            edges[op.value].append(op.source)
        needs[op.value].update(op.fields)
    work = deque(needs)
    while work:
        value = work.popleft()
        for source in edges[value]:
            if not needs[value] <= needs[source]:
                needs[source].update(needs[value])
                work.append(source)
    return needs


class Flow:
    """One graph per function and record type. Scope bindings have unique IDs."""

    def __init__(self, record, fields, providers, summaries):
        self.record = record
        self.all = tuple(fields)
        self.array = f"Array<{record}>"
        self.providers = providers
        self.summaries = summaries
        self.ops = []
        self.types = {}
        self.locals = set()
        self.calls = []

    def node(self, kind, site, typ, source=None):
        value = len(self.types)
        self.types[value] = typ
        self.ops.append(Op(kind, site, value, source))
        return value

    def use(self, kind, x, value, fields):
        if value is not None:
            self.ops.append(Op(kind, x.pos, value, fields=tuple(sorted(fields))))

    def escape(self, x, value):
        self.use("escape", x, value, self.all)

    def visit(self, x, env):
        if not isinstance(x, Node):
            if isinstance(x, (list, tuple)):
                for arg in x:
                    self.escape(arg, self.visit(arg, env))
            return None
        a = x.args
        if x.op == "id":
            return env.get(a[0])
        if x.op == "index":
            self.escape(a[1], self.visit(a[1], env))
            array = self.visit(a[0], env)
            if array is not None:
                return self.node("element", x.pos, self.record, array)
        elif x.op == "field":
            value = self.visit(a[0], env)
            if value is not None:
                if self.types[value] == self.record:
                    self.use("read", x, value, (a[1],))
                elif a[1] == "len":
                    self.use("length", x, value, ())
                else:
                    self.escape(x, value)
        elif x.op == "call":
            self.call(x, env)
        else:
            # Unknown operation, return, mutable alias or whole-record store.
            self.visit(a, env)
        return None

    def call(self, x, env):
        head, args = x.args
        if head.op == "field":
            dst = self.visit(head.args[0], env)
            for arg in args:
                value = self.visit(arg, env)
                if dst in self.locals and head.args[1] == "push" and value is not None:
                    self.ops.append(Op("append", x.pos, dst, value))
                else:
                    self.escape(arg, value)
            if head.args[1] != "push":
                self.escape(x, dst)
            return
        callee = head.args[0]
        for i, arg in enumerate(args):
            if arg.op == "unary" and arg.args[0] in ("&", "&mut "):
                value = self.visit(arg.args[1], env)
                if value is None:
                    continue
                if (
                    callee in self.providers
                    and i == len(args) - 1
                    and arg.args[0] == "&mut "
                    and value in self.locals
                    and arg.args[1].op == "id"
                ):
                    self.calls.append((head, value))
                    self.ops.append(Op("produce", x.pos, value))
                    continue
                summary = self.summaries.get((callee, i))
                if arg.args[0] == "&" and summary is not None:
                    self.use("call", x, value, summary)
                    continue
                self.escape(arg, value)
            else:
                self.escape(arg, self.visit(arg, env))

    def block(self, rows, env):
        env = env.copy()
        for row in rows:
            a = row.args
            if row.op in ("let", "var"):
                key, _, rhs = a
                if rhs.op == "init" and rhs.args == (self.array,):
                    env[key] = self.node("buffer", row.pos, self.array)
                    self.locals.add(env[key])
                else:
                    value = self.visit(rhs, env)
                    if value is not None:
                        if row.op == "let" and self.types[value] == self.record:
                            env[key] = self.node("copy", row.pos, self.record, value)
                        else:
                            self.escape(row, value)
            elif row.op in ("if", "while", "loop"):
                self.escape(a[0], self.visit(a[0], env))
                self.block(a[1], env)
                self.block(a[2], env)
            else:
                self.visit(a, env)

    def analyze(self, fn):
        pos, params, _, body = fn
        inputs = {}
        env = {}
        for i, (name, typ) in enumerate(params.items()):
            if typ == "&" + self.array:
                inputs[i] = env[name] = self.node("input", pos, self.array)
        self.block(body, env)
        return inputs, solve(self.ops)


def analysis(base, records, trace):
    """Yield producer call sites, demanded fields and original schema."""
    by_record = defaultdict(set)
    for key, record in records.items():
        params = list(base.fns[key][1].values())
        if (
            record not in base.records
            or not params
            or params[-1] != f"&mut Array<{record}>"
        ):
            raise ValueError(f"invalid provider {key}")
        by_record[record].add(key)
    for record, producers in by_record.items():
        summaries = {}
        fields = base.records[record]
        for name in base.done:  # callee before caller, recursion already rejected
            flow = Flow(record, fields, producers, summaries)
            inputs, needs = flow.analyze(base.fns[name])
            for i, value in inputs.items():
                summaries[name, i] = frozenset(needs[value])
            if inputs or flow.calls:
                trace["graphs"][name + ":" + record] = {
                    "types": flow.types,
                    "ops": [asdict(op) for op in flow.ops],
                }
            for head, value in flow.calls:
                key = head.args[0]
                wanted = frozenset(needs[value])
                yield name, head, key, wanted, fields


def log_site(trace, name, head, key, wanted, target):
    trace["sites"].append(
        {
            "caller": name,
            "site": head.pos,
            "producer": key,
            "fields": sorted(wanted),
            "target": target,
        }
    )


def specialize(source, providers, *, budget=8, **options):
    """Compile a library with a bounded set of call-site variants.

    Providers are explicitly supplied by the build host. No loading from
    source code. Generated source passes through the normal frontend again.
    """
    base = Compiler(source, **options)
    base.build(library=True)
    extra = []
    changes = {}
    cache = {}
    trace = {"graphs": {}, "sites": []}
    records = {key: p.record for key, p in providers.items()}
    for name, head, key, wanted, fields in analysis(base, records, trace):
        signature = key, wanted
        if signature not in cache:
            variant = key
            if wanted < fields.keys() and len(extra) < budget:
                symbol = f"novaSpec{len(extra)}_{key}"
                if symbol in base.fns:
                    raise ValueError("specialization name collision")
                code = providers[key].emit(symbol, wanted)
                if code:
                    extra.append(code)
                    variant = symbol
            cache[signature] = variant
        target = cache[signature]
        log_site(trace, name, head, key, wanted, target)
        if target != key:
            changes[head.pos] = (key, target)
    if not changes:
        return base, trace
    final = Compiler(source + "\n" + "\n".join(extra), **options)
    for old, new in set(changes.values()):
        _, params, ret, _ = base.fns[old]
        _, actual, result, _ = final.fns[new]
        if list(params.values()) != list(actual.values()) or result != ret:
            raise ValueError("specialization signature mismatch")

    def redirect(x):
        if isinstance(x, Node):
            if x.op == "call" and x.args[0].pos in changes:
                head = x.args[0]
                old, new = changes[head.pos]
                if head.op == "id" and head.args == (old,):
                    head.args = (new,)
                    del changes[head.pos]
            redirect(x.args)
        elif isinstance(x, (tuple, list)):
            for arg in x:
                redirect(arg)

    for name in base.fns:
        redirect(final.fns[name][3])
    if changes:
        raise ValueError("unresolved specialization site")
    final.build(library=True)
    return final, trace
