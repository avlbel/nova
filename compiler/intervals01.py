"""Forward facts for checked usize expressions. Never infer a storage contract."""
from diagnostics01 import conjuncts
from syntax01 import Error

MAX = 2**64 - 1
FULL = (0, MAX)


def ranged(t):
    return bool(t and t.startswith("int["))


def bounds(t):
    return tuple(map(int, t[4:-1].split(".."))) if ranged(t) else FULL


def scalar(t):
    return "usize" if ranged(t) else t


def storage(t):
    high = bounds(t)[1]
    return next(f"uint{b}_t" for b in (8, 16, 32, 64) if high < 1 << b)


def intersect(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return (lo, hi) if lo <= hi else a  # No assumptions on dead paths.


class Facts:
    def __init__(self):
        self.known = {}
        self.ge = set()

    def branch(self, cond, truth, env, intervals):
        out = Facts()
        out.known = self.known.copy()
        out.ge = self.ge.copy()
        for term in conjuncts(cond) if truth else (cond,):
            out._refine(term, truth, env, intervals)
        return out

    def _refine(self, cond, truth, env, intervals):
        if not cond or cond.op != "binary":
            return
        op, l, r = cond.args
        if op not in ("==", "!=", "<", ">", "<=", ">="):
            return
        if not truth:
            op = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}[op]
        if l.op == "literal" or (op in ("<", "<=") and r.op != "literal"):
            l, r = r, l
            op = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(op, op)
        key = stable(l, env)
        if not key:
            return
        other = stable(r, env)
        if other and op in (">=", ">", "=="):
            self.ge.add((key, other))
        if r.op == "literal" and r.args[0].isdecimal():
            n = int(r.args[0])
            a, b = intersect(intervals.get(id(l), FULL), self.known.get(key, FULL))
            limit = {"==": (n, n), "!=": (a + (a == n), b - (b == n)),
                     ">": (n+1, MAX), ">=": (n, MAX),
                     "<": (0, n-1), "<=": (0, n)}[op]
            self.known[key] = intersect((a, b), limit)


def stable(x, env):
    """Only immutable bindings and their fields survive arbitrary calls/loops."""
    path = ()
    while x.op == "field":
        path = (x.args[1],) + path
        x = x.args[0]
    if x.op == "id":
        k = x.args[0]
        v = env.get(k)
        if v and not v.writable and not v.t.startswith("&"):
            return (k,) + path


def arithmetic(op, left, right, ordered):
    """Mathematical result before usize overflow checks."""
    a, b = left
    c, d = right
    if op == "+":
        return a+c, b+d
    if op == "-":
        return (max(0, a-d) if ordered else a-d), b-c
    if op == "*":
        return a*c, b*d
    if d == 0:
        return FULL
    if op == "/":
        return a//d, b//max(1, c)
    if op == "%":
        if c == d and a // d == b // d:
            return a % d, b % d
        return 0, min(b, d-1)
    return FULL


def check_write(target, incoming, expr, pos, guard, *, checked_by_callee=False):
    a, b = incoming
    low, high = bounds(target)
    if b < low or a > high:
        raise Error(pos, f"expected {target}, inferred {a}..{b}", "E_RANGE_WRITE")
    checks = []
    if a < low:
        checks.append(f"{expr}>=UINT64_C({low})")
    if b > high:
        checks.append(f"{expr}<=UINT64_C({high})")
    if checks and not checked_by_callee:
        guard(" && ".join(checks), "range " + target, pos)
    return intersect(incoming, (low, high))
