"""Offline field-contract experiment. Only for the two single-Store kernels."""
import re
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import compiler01
from compact01 import nodes, writes
from memory01 import container_code

MODES = ("usize", "auto", "fixed", "range")
DOMAINS = {"world": {"energy": 7, "x": 4095}, "cache": {"value": 65520}}
MAX = 2**64 - 1


def bits(top):
    return next(b for b in (8, 16, 32, 64) if top < 1 << b)


def source(kind, mode):
    text = (ROOT / "generalization" / (kind + ".nova")).read_text()
    for field, top in DOMAINS[kind].items():
        typ = {"fixed": f"u{bits(top)}", "range": f"int[0..{top}]"}.get(mode, "usize")
        text = text.replace(f"    {field}: usize\n", f"    {field}: {typ}\n")
    return text


def analyse(body, fields):
    # Follow only unique immutable names in these two kernels.
    ast = list(nodes(body))
    bindings = [x.args[0] for x in ast if x.op in ("bind", "var", "let")]
    unique = {k for k in bindings if bindings.count(k) == 1}
    snapshots = {x.args[0] for x in ast if x.op == "bind" and x.args[0] in unique}
    immutable = {x.args[0]: x.args[2] for x in ast if x.op == "let" and x.args[0] in unique}
    if snapshots & writes(body) or any(x.op == "assign" and x.args[0].op == "field" for x in ast):
        raise ValueError("mutable snapshot")
    sites = {k: [] for k in fields}
    for x in ast:
        if x.op == "record":
            for k, expr in x.args[1]:
                if k in fields:
                    sites[k].append(expr)
        if x.op == "call" and x.args[0].op == "field":
            method = x.args[0].args[1]
            if method.startswith("set_") and method[4:] in sites:
                sites[method[4:]].append(x.args[1][1])

    def bound(x, k):
        a = x.args
        if x.op == "literal":
            return int(a[0])
        if x.op == "id" and a[0] in immutable:
            return bound(immutable[a[0]], k)
        if x.op == "binary":
            op, left, right = a
            if op == "%" and right.op == "literal" and int(right.args[0]):
                return int(right.args[0]) - 1
            if op == "-" and left.op == "field":
                obj, field = left.args
                if field == k and obj.op == "id" and obj.args[0] in snapshots:
                    # Checked unsigned subtraction cannot increase the old bound.
                    return 0
        return MAX

    return {k: [(x, bound(x, k)) for x in exprs] for k, exprs in sites.items()}


def compile_study(text, mode):
    contracts = {}

    def lower(m):
        k, typ, width, end = m.groups()
        contracts[k] = (1 << int(width)) - 1 if width else int(end)
        return f"    {k}: usize"

    text = re.sub(r"^    (\w+): (u(8|16|32)|int\[0\.\.(\d+)\])$", lower, text, flags=re.M)
    c = compiler01.Compiler(text, opt_ranges=True, birth=False)
    if len(c.entities) != 1 or list(c.fns) != ["run"]:
        raise ValueError("single kernel required")
    entity = next(iter(c.entities))
    fields = {k for k, t in c.records[entity].items() if t == "usize" and k not in ("id", "key")}
    if set(contracts) != (fields if mode in ("fixed", "range") else set()):
        raise ValueError("contract mismatch")
    sites = analyse(c.fns["run"][-1], fields)
    storage, guards = {}, {}
    for k, uses in sites.items():
        limit = contracts.get(k, MAX)
        for x, upper in uses:
            if upper > limit:
                if x.op == "literal":
                    raise ValueError(f"{x.pos}: {k} exceeds {limit}")
                guards[id(x)] = (k, limit)
        upper = max((u for _, u in uses), default=MAX) if mode == "auto" else limit
        storage[k] = bits(upper)

    class Checked(compiler01.Function):
        def value(self, x, want=None):
            v = super().value(x, want)
            if id(x) in guards:
                k, limit = guards[id(x)]
                self.guard(f"{v.c} <= UINT64_C({limit})", f"{k} exceeds {limit}", x.pos)
            return v

    def physical(*args, **kw):
        if kw.get("compact_fields") is not None:
            # Only the private slot changes. Snapshot arithmetic remains usize.
            schema = c.records[entity]
            members = []
            for k in schema:
                if k in ("key", "id"):
                    continue
                width = storage.get(k)
                typ = f"uint{width}_t" if width else "NLocalLink"
                members.append((width if width else 32, f"{typ} f_{k};"))
            kw["compact_fields"] = "".join(v for _, v in sorted(members, key=lambda x: -x[0]))
        return container_code(*args, **kw)

    if mode == "usize":
        code = c.build(True)
    else:
        with patch.object(compiler01, "Function", Checked), patch.object(compiler01, "container_code", physical):
            code = c.build(True)
    if c.info["run"].get("compact_store", {}).get("layout") != "Local":
        raise ValueError("outside supported kernels")
    return code, storage, len(guards)
