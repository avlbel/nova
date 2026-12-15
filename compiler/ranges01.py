"""Guarded range proofs for counted loops over local Array<usize> values.

Analyze only validated syntax. Unknown constructs invalidate the whole plan.
A loop may mutate its own counter, local scratch state and one final group
of independent outputs. This keeps all inputs to the recurrence invariant.
"""

LIMIT = 2**24
MAX = 2**64 - 1


class Unknown(Exception):
    pass


def need(ok):
    if not ok:
        raise Unknown


def name(x):
    need(x.op == "id")
    return x.args[0]


def number(x):
    need(x.op == "literal" and x.args[0].isdecimal())
    return int(x.args[0])


def binary(x, op):
    need(x.op == "binary" and x.args[0] == op)
    return x.args[1:]


def increment(row, key):
    need(row.op == "assign" and name(row.args[0]) == key)
    left, right = binary(row.args[1], "+")
    need(name(left) == key and number(right) == 1)


def method(row, op):
    need(row.op == "do")
    head, args = row.args[0].args
    need(head.op == "field" and head.args[1] == op and len(args) == 1)
    return name(head.args[0]), args[0]


class Proof:
    def __init__(self, params):
        self.params = params
        self.guards = ["SIZE_MAX == UINT64_MAX"]
        self.guards.extend(f"v_{k} <= {LIMIT}" for k in params)
        self.loops = 0
        self.reservations = {}

    def bound(self, x, arrays):
        if x.op == "field":
            need(x.args[1] == "len")
            key = name(x.args[0])
            return arrays[key][0], arrays[key][1]
        if x.op == "literal":
            n = number(x)
            need(n <= LIMIT)
            return n, n
        k = name(x)
        need(k in self.params)
        return k, LIMIT

    def upper(self, x, values, arrays, indices):
        """Inclusive maximum. All operands are unsigned and nonnegative."""
        if x.op == "literal":
            return number(x)
        if x.op == "id":
            return values[name(x)]
        if x.op == "index":
            length, _, high = arrays[name(x.args[0])]
            idx = x.args[1]
            if idx.op == "id":
                need(indices[name(idx)] == length)
            else:
                # The reverse traversal (n - i) - 1 cannot underflow.
                diff, one = binary(idx, "-")
                n, i = binary(diff, "-")
                need(number(one) == 1 and indices[name(i)] == length)
                need(self.bound(n, arrays)[0] == length)
            return high
        need(x.op == "binary")
        op, l, r = x.args
        a = self.upper(l, values, arrays, indices)
        b = self.upper(r, values, arrays, indices)
        if op == "%":
            need(number(r) > 0)
            return min(a, b - 1)
        need(op in ("+", "*"))
        high = a + b if op == "+" else a * b
        need(high <= MAX)
        return high

    def block(self, rows, values, arrays, indices, local):
        for row in rows:
            if row.op in ("let", "var"):
                k, t, expr = row.args
                local.add(k)
                if expr.op == "init":
                    need(expr.args[0] == "Array<usize>")
                    arrays[k] = (None, 0, 0)
                else:
                    need(t == "usize" or (t is None and expr.op == "index"))
                    values[k] = self.upper(expr, values, arrays, indices)
            elif row.op == "assign":
                k = name(row.args[0])
                need(k in local and k in values and number(row.args[1]) == 0)
                values[k] = 0
            elif row.op == "do":
                k, arg = method(row, "truncate")
                need(k in local)
                # Retain the checked truncate. Subsequent reads use actual len.
                _, count, high = arrays[k]
                need(name(arg) in values)
                arrays[k] = (("len", id(row)), count, high)
            else:
                need(row.op == "while")
                self.loop(row, values, arrays, indices, local)

    def loop(self, row, values, arrays, indices, local):
        cond, body, _ = row.args
        left, right = binary(cond, "<")
        i = name(left)
        need(i in local and values[i] == 0 and len(body) >= 2)
        increment(body[-1], i)
        length, count = self.bound(right, arrays)
        need(length is not None)
        self.loops += 1
        # Split local setup (including nested reductions) from output writes.
        split = len(body) - 2
        if body[split].op == "do":
            while split and body[split - 1].op == "do":
                split -= 1
        actions = body[split:-1]
        inner = dict(values)
        inner[i] = max(0, count - 1)
        buffers = dict(arrays)
        active = dict(indices, **{i: length})
        self.block(body[:split], inner, buffers, active, set())
        last = actions[-1]
        if last.op == "do":
            for action in actions:
                k, expr = method(action, "push")
                need(k in local and arrays[k][0] is None)
                high = self.upper(expr, inner, buffers, active)
                need(isinstance(length, (int, str)))
                bound = str(length) if isinstance(length, int) else "v_" + length
                self.guards.append(f"{bound} <= NOVA_LIMIT(size_t)")
                self.reservations[k] = bound
                arrays[k] = (length, count, high)
        elif last.op == "assign":
            k = name(last.args[0])
            need(k in local and k != i and k not in active)
            old, term = binary(last.args[1], "+")
            need(name(old) == k)
            # No dependence on a changing accumulator, even via local aliases.
            need(all(k not in s.names() for s in body[:split]))
            need(k not in term.names())
            high = values[k] + count * self.upper(term, inner, buffers, active)
            need(high <= MAX)
            values[k] = high
        else:
            # Stable compaction: w starts at zero, advances at most once
            # per iteration, so w <= i < len. Writes preserve element bounds.
            need(last.op == "if")
            test, yes, no = last.args
            need(len(yes) == 2 and not no and yes[0].op == "assign")
            dest, val = yes[0].args
            need(dest.op == "index")
            k, w = map(name, dest.args)
            need(k in local and w in local and w != i and values[w] == 0)
            need(arrays[k][0] == length and w not in test.names())
            need(all(w not in s.names() for s in body[:split]))
            need(w not in val.names())
            increment(yes[1], w)
            a, b = binary(test, "==")
            for x in (a, b):
                self.upper(x, inner, buffers, active)
            need(self.upper(val, inner, buffers, active) <= arrays[k][2])
            values[w] = count
        values[i] = count


def analyze(params, ret, body, placement, reservations=None):
    try:
        need(ret == "usize" and all(t == "usize" for t in params.values()))
        need(body and body[-1].op == "return")
        need(all(p["above"] is None for p in placement))
        proof = Proof(params)
        values = dict.fromkeys(params, LIMIT)
        proof.block(body[:-1], values, {}, {}, set())
        need(proof.loops and name(body[-1].args[0]) in values)
        # One allocation per name, each filled by one proved loop.
        if reservations is not None and len(proof.reservations) == len(placement):
            reservations.update(proof.reservations)
        return list(dict.fromkeys(proof.guards))
    except (Unknown, KeyError):
        return None
