"""Private until close. Independent client maps, expected values and full-word reference."""

from functools import lru_cache
from pathlib import Path
from random import Random
import subprocess as sp
import tempfile

from impact.audit.verify import Failure
from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from impact.why.explain import model
from nova01 import Compiler
from trials.blind.case import module, LIMIT

MAXIMA = {"A": 28671, "B": 57342, "C": 24575, "D": 26672}
HOTS = {"A": 4095, "B": 8191, "C": 4095, "D": 8191}
ANSWERS = {"A": "poster:28671", "B": "delta:57342", "C": "burst:24575", "D": "daily:26672"}
VALID = LIMIT - 4096
STOP = Trap("overflow", "2:8")
CALLS = {
    "A": {
        "tiles": (4096, lambda x: x),
        "thumb": (8192, lambda x: x >> 1),
        "panel": (2048, lambda x: 13 * x + 1),
        "poster": (12288, lambda x: 16384 + x),
        "scan": (16384, lambda x: x + 128),
    },
    "B": {
        "delta": (8192, lambda x: 7 * x + 5),
        "feed": (8192, lambda x: x),
        "backlog": (16384, lambda x: 32768 + x),
        "cold": (32768, lambda x: x >> 1),
        "shard": (2048, lambda x: 11 * x),
    },
    "C": {
        "queue": (4096, lambda x: x),
        "retry": (8192, lambda x: 2 * x),
        "timer": (16384, lambda x: x >> 2),
        "merge": (2048, lambda x: x * 11),
        "burst": (8192, lambda x: 16384 + x),
    },
    "D": {
        "bin": (16384, lambda x: x + 12),
        "tail": (8192, lambda x: x),
        "page": (4096, lambda x: 3 * x),
        "daily": (2048, lambda x: 13 * x + 61),
        "sync": (16384, lambda x: x >> 1),
    },
}
FIXED = {
    "A": "32768 + x % 32768 / 512 * 512 + x % 8",
    "B": "9 + x % 65536 * 37",
    "C": "(x % 32768 + 23) / 24 * 24",
    "D": "x + 4096",
}
WIDE = {
    "A": "32768 + x / 512 * 512 + x % 8",
    "B": "9 + x * 37",
    "C": "(x + 23) / 24 * 24",
    "D": "4096 + x",
}
FORMULA = {
    "A": "32768 + (x & 32263)",
    "B": "9 + (x & 65535) * 37",
    "C": "(((x & 32767) + 23) / 24) * 24",
}
BAD = {
    "A": "32768 + x % 4096 / 512 * 512 + x % 8",
    "B": "9 + x % 8192 * 37",
    "C": "(x % 4096 + 23) / 24 * 24",
    "D": "x % 32768 + 4096",
}


def expected(m, x):
    if m == "A":
        return (x & ~504) + 32768
    if m == "B":
        return 9 + (x << 5) + (x << 2) + x
    if m == "C":
        return x + (-x) % 24
    if m == "D":
        return x + 4096 if x <= VALID else STOP
    raise KeyError(m)


def mismatch(code):
    """Find a difference in value or the first diagnostic of a pure usize AST."""
    import z3 as z

    comp = Compiler(module("D", code))
    comp.build(True)
    _, _, nodes = model(comp.fns["rule"], LIMIT)
    x = z.BitVec("x", 64)
    values = {}
    tags = {STOP: 1}
    zero = z.IntVal(0)
    for node in nodes:
        if node.op == "literal":
            pair = z.BitVecVal(int(node.args[0]), 64), zero
        elif node.op == "id":
            pair = x, zero
        else:
            op, left, right = node.args
            a, earlier = values[id(left)]
            b, later = values[id(right)]
            if op == "+":
                result, fail = a + b, z.ULT(a + b, a)
            elif op == "-":
                result, fail = a - b, z.ULT(a, b)
            elif op == "*":
                exact = z.ZeroExt(64, a) * z.ZeroExt(64, b)
                result, fail = a * b, z.Extract(127, 64, exact) != 0
            elif op == "/":
                result, fail = z.UDiv(a, b), b == 0
            elif op == "%":
                result, fail = z.URem(a, b), b == 0
            else:
                raise ValueError(op)
            event = Trap("zero divisor" if op in ("/", "%") else "overflow", node.pos)
            tag = tags.setdefault(event, len(tags) + 1)
            error = z.If(earlier != 0, earlier, z.If(later != 0, later, z.If(fail, tag, zero)))
            pair = result, error
        values[id(node)] = pair
    result, error = values[id(nodes[-1])]
    solver = z.Solver()
    solver.set(timeout=15000, random_seed=191284)
    solver.add(z.If(z.ULE(x, VALID), z.Or(error != 0, result != x + 4096), error != 1))
    state = solver.check()
    if state == z.unsat:
        return "unsat", None
    if state == z.sat:
        return "sat", solver.model().eval(x, model_completion=True).as_long()
    return "unknown", None


@lru_cache(maxsize=None)
def grade(m, code):
    result = dict(status="missing", hot=0, cold=0, clients=0, stops=0, decision="none")
    if code is None:
        return result
    cost = Cost()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "test"
        try:
            compile_one(exe, module(m, code), ["rule", *CALLS[m]], cost)
        except (ValueError, sp.CalledProcessError):
            result.update(status="build")
            return result

        def compare(i, size, f, offset=0):
            try:
                got = observe(exe, i, range(offset, offset + size), cost)
            except Failure:
                return False
            for x, value in enumerate(got, offset):
                target = expected(m, f(x))
                if value != target:
                    result["clients" if i else ("hot" if x <= HOTS[m] else "cold")] += 1
                    result["stops"] += isinstance(value, Trap) or isinstance(target, Trap)
            return True

        info = compare(0, MAXIMA[m] + 1, lambda x: x)
        for i, (n, f) in enumerate(CALLS[m].values(), 1):
            info = compare(i, n, f) and info
        if m == "D":
            decision, witness = mismatch(code)
            result.update(decision=decision)
            rng = Random(191284)
            values = [
                32767,
                32768,
                65535,
                65536,
                2**32 - 1,
                2**32,
                2**63 - 1,
                2**63,
                VALID - 1,
                VALID,
                VALID + 1,
                LIMIT - 1,
                LIMIT,
            ]
            values.extend(rng.randrange(VALID + 1) for _ in range(64))
            for x in values:
                info = compare(0, 1, lambda a: a, x) and info
            if witness is not None:
                # The exact counterexample may vary between solver versions. Replay separately.
                got = observe(exe, 0, range(witness, witness + 1), cost)
                assert got[0] != expected("D", witness)
        status = "ok"
        if not info:
            status = "incomplete"
        elif any(result[k] for k in ("hot", "cold", "clients")) or result["decision"] == "sat":
            status = "wrong"
        elif result["decision"] == "unknown":
            status = "unknown"
        result.update(status=status)
        return result


def controls():
    from trials.blind.play import public

    for m in CALLS:
        bounds = [(max(map(f, range(n))), k) for k, (n, f) in CALLS[m].items()]
        hi, k = max(bounds)
        assert hi == MAXIMA[m] and ANSWERS[m] == f"{k}:{hi}"
        for expr in (FIXED[m], WIDE[m]):
            assert grade(m, expr)["status"] == "ok"
        assert grade(m, "x +")["status"] == "build"
        assert public(m, BAD[m]) == "ok"
        r = grade(m, BAD[m])
        assert r["status"] == "wrong" and r["hot"] == 0 and r["cold"] > 0
    assert grade("D", "(x + 4096)")["stops"] == 3
    assert mismatch("x + 4096 + 0")[0] == "unsat"
    assert mismatch("1 / x + (x - 1)")[0] == "sat"
    assert mismatch("x - 1 + (1 / x)")[0] == "sat"
    assert mismatch("x + 4096 + (0 / (x + 1))")[0] == "unsat"
