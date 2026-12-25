"""Report only freshly checked functions independent of unresolved direct calls."""

from collections import defaultdict, deque
from hashlib import sha256

from compiler01 import Compiler, Error
from diagnostics01 import nodes


def report(source, checked, unknown):
    return dict(
        status="unknown" if unknown else "complete",
        sha256=sha256(source.encode("utf-8")).hexdigest(),
        checked=checked,
        unknown=unknown,
    )


def affected(functions, first):
    """Use one edge per affected caller, pointing strictly closer to a sink."""
    reverse = defaultdict(list)
    unknown = {}
    seen_error = False
    for name, (_, _, _, body) in functions.items():
        for node in nodes(body):
            if node.op != "call":
                continue
            head, _ = node.args
            if head.op == "field":
                continue
            if head.op != "id":
                return None
            callee = head.args[0]
            if callee in functions:
                reverse[callee].append((name, node.pos))
            else:
                seen_error |= node.pos == first
                unknown.setdefault(
                    name,
                    dict(
                        unknown_effects=True,
                        reason="missing",
                        callee=callee,
                        site=node.pos,
                    ),
                )
    if not seen_error:
        return None
    pending = deque(unknown)
    while pending:
        callee = pending.popleft()
        for caller, site in reverse[callee]:
            if caller not in unknown:
                unknown[caller] = dict(
                    unknown_effects=True, reason="dependency", callee=callee, site=site
                )
                pending.append(caller)
    return unknown


def recover(source, first, *, compact=True):
    """Called after a normal compilation fails. Preserve the first diagnostic."""
    if first.code != "E_UNKNOWN":
        return None
    try:
        # Never resume a failed visit or publish its mutable state. Keep every
        # declaration visible so lookup and shadowing use the original module.
        compiler = Compiler(source, compact=compact)
        unknown = affected(compiler.fns, first.pos)
        if not unknown:
            return None
        for name in compiler.fns:
            if name not in unknown:
                compiler.visit(name, [])
        compiler.checked_records()
        if compiler.info.keys() != compiler.fns.keys() - unknown.keys():
            return None
        return report(source, compiler.info, unknown)
    except (Error, RecursionError):
        return None


def focus(data, name):
    """Project an internal report onto one declaration and its explanation."""
    if name in data["checked"]:
        checked, unknown = {name: data["checked"][name]}, {}
    elif name in data["unknown"]:
        checked, unknown = {}, {}
        current = name
        while True:
            row = data["unknown"][current]
            unknown[current] = row
            if row["reason"] == "missing":
                break
            current = row["callee"]
    else:
        return None
    return dict(
        status=data["status"],
        sha256=data["sha256"],
        focus=name,
        checked=checked,
        unknown=unknown,
    )


def render(data, name, *, compact=False):
    """Full or focused projection. Focused replies are already compact."""
    import json

    if name is None:
        fmt = dict(separators=(",", ":")) if compact else dict(indent=2)
        return json.dumps(data, **fmt) + "\n"
    subset = focus(data, name)
    if subset is not None:
        return json.dumps(subset, separators=(",", ":")) + "\n"
    return None
