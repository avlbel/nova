"""An opt-in extension of Once for fresh loop counters and multiple record fields."""

from dataclasses import dataclass

from ranges01 import Unknown, name, need, number
from versus_c.call_range.project import Use, mask
from versus_c.call_range.width import bound
from versus_c.pipeline.join import counted, indexed, pure
from versus_c.pipeline.once import Once
from versus_c.pipeline.reuse import Reads


class Records(Reads):
    def __init__(self, *args):
        self.constructors = {}
        super().__init__(*args)

    def eval(self, x, want=None):
        value = super().eval(x, want)
        if x.op == "record":
            self.constructors[id(x)] = value.c
        return value


def counter(start, previous):
    if start.op == "var":
        key, typ, zero = start.args
        need(typ == "usize")
    else:
        need(start.op == "assign")
        lhs, zero = start.args
        key = name(lhs)
        need(key == previous)
    need(number(zero) == 0)
    return key


@dataclass(frozen=True)
class View:
    dest: str
    field: str
    use: Use
    proof: object


def view(f, loop, index, records, facts):
    owner, writes = counted(loop, index)
    need(owner == records and len(writes) == 1 and writes[0].op == "assign")
    lhs, call = writes[0].args
    dest = indexed(lhs, index)
    need(f.params.get(dest) == "&mut Array<usize>" and call.op == "call")
    callee, args = call.args
    target = name(callee)
    need(target in f.comp.fns and len(args) == 1 and args[0].op == "field")
    base, field = args[0].args
    need(indexed(base, index) == records and field in facts)
    interval = facts[field]
    bits = mask(interval)
    need(bits is not None)
    proof = bound(f.comp.fns[target], interval)
    need(proof is not None)
    use = Use(f.owner_name, target, call.pos, args[0].pos, interval, bits)
    return View(dest, field, use, proof)


def plan(f, body):
    need(f.result == "usize" and len(body) == 7)
    init, supply, init2, left, init3, right, ret = body
    need(init.op == "var")
    i = counter(init, None)
    j = counter(init2, i)
    k = counter(init3, j)
    need(ret.op == "return" and name(ret.args[0]) == k)
    count, steps = counted(supply, i)
    need(f.params.get(count) == "&Array<usize>")
    store = steps[-1]
    need(store.op == "assign")
    dest, constructor = store.args
    records = indexed(dest, i)
    need(constructor.op == "record")
    tag, fields = constructor.args
    need(f.params.get(records) == f"&mut Array<{tag}>")
    need(all(t == "usize" for t in f.comp.records[tag].values()))
    # Keep sites already handled (or deliberately declined) by Once unchanged.
    need(len(fields) > 1 or i != j or i != k)

    # In the checked supplier only reads of immutable inputs at the
    # induction variable are allowed. No other effects, skips or exits.
    names = set()
    for stmt in steps[:-1]:
        need(stmt.op == "let")
        local, _, value = stmt.args
        need(id(value) in f.intervals)
        pure(value, i, f.params, names)
        names.add(local)
    facts = {}
    for field, value in fields:
        pure(value, i, f.params, names)
        need(id(value) in f.intervals)
        facts[field] = f.intervals[id(value)]
    first = f.statement_lines[id(supply)][0]
    cut = f.statement_lines[id(store)][1]
    need(not any(first <= at < cut for at in f.checks))
    views = (view(f, left, j, records, facts), view(f, right, k, records, facts))
    outputs = {records, views[0].dest, views[1].dest}
    need(len(outputs) == 3)
    need(all(key in outputs or typ == "&Array<usize>" for key, typ in f.params.items()))
    return (i, j, k), count, records, constructor, views, cut


class Carry(Once):
    function = Records
    carry = True

    def checked_function(self, key, params, ret, body):
        f = super().checked_function(key, params, ret, body)
        if key in self.plans:
            return f
        try:
            counters, count, records, ctor, views, cut = plan(f, body)
        except Unknown:
            return f

        i = counters[0]
        # All three counters start at zero and end at n on this path. Use
        # only i in the fast branch. No source name substitution is needed.
        value = f.constructors[id(ctor)] if self.carry else f"v_{records}->data[v_{i}]"
        insert = []
        for v in views:
            local = "call_arg_" + str(len(self.inlined))
            insert.append(f"{self.width} {local} = ({self.width})({value}.f_{v.field});")
            expr = v.proof.render(local, self.width)
            insert.append(f"v_{v.dest}->data[v_{i}] = (size_t)({expr});")
            self.inlined.append((v.use, v.proof.result))
            self.uses.append(v.use)

        # The original declaration, supplier, index checks and constructor
        # stay in the fast path. Array extents and all scalar operations of
        # both projections have independent proofs. Fallback is untouched.
        cond = " && ".join(f"v_{k}->len == v_{count}->len" for k in params if k != count)
        start = f.statement_lines[id(body[0])][0]
        end = f.statement_lines[id(body[1])][1]
        fast = f.lines[start:cut] + insert + f.lines[cut:end]
        path = self.fast_path(key, params, count, views, fast + [f"return v_{i};"])
        f.lines = f.lines[:start] + [f"if ({cond}) {{"] + path + ["}"] + f.lines[start:]
        self.plans[key] = dict(
            passes=1,
            guard=cond,
            carry=self.carry,
            counters=counters,
            fields=[v.field for v in views],
        )
        return f

    def fast_path(self, key, params, count, views, lines):
        return lines


class Reload(Carry):
    carry = False
