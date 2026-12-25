"""Count distinct source fields actually queried by the installed B4 checker."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import copy_fields
import member_patch
import order_check
import member_host
import snapshot_fields
import snapshot_ref

HERE = Path(__file__).resolve().parent
PROBE = (HERE / "member_observe.py").read_text()


def execute(folder, data, mode="plain", *, env=None):
    cmd = [sys.executable, "-S", "-c", PROBE, mode]
    p = sp.run(cmd, input=data, capture_output=True, cwd=folder, timeout=180,
               env=dict(os.environ if env is None else env, PYTHONHASHSEED="0"))
    assert not p.returncode and not p.stderr, (folder.name, p.stderr[-700:])
    return [json.loads(row) for row in p.stdout.splitlines()]


def initializers(ref):
    kinds = {}
    values = {}

    def visit(body):
        for s in body:
            if s.op in ("if", "while", "loop"):
                visit(s.args[1])
                visit(s.args[2])
            elif s.op in ("let", "var"):
                _, annotation, expr = s.args
                values[ref.indices[s.pos] + 1] = expr
                kinds[ref.indices[s.pos] + 1] = s.op + "/" + ("typed" if annotation else expr.op)

    for _, _, _, body in ref.tree.functions.values():
        visit(body)
    return kinds, values


def parameters(ref):
    params = {}
    for name, lo, hi, _, body, _ in ref.tree.heads:
        if body:
            signature = ref.tree.functions[ref.items[name][0]][1]
            for at, _, _ in ref.tree.spans[lo:hi]:
                typ = signature[ref.items[at][0]]
                params[at] = typ[5:] if typ.startswith("&mut ") else typ.removeprefix("&")
    return params


def from_signature(ref, params, values, receiver, form, use):
    # Examine only one initializer. No inference along longer chains.
    if form not in ("index", "param", "let/index", "var/index", "let/id", "var/id"):
        return False
    if "/" in form:
        expr = values[ref.targets[use] - 1]
        base = expr.args[0] if expr.op == "index" else expr
        if base.op != "id":
            return False
        use = ref.indices[base.pos]
    if use is None:
        return False
    typ = params.get(ref.targets[use] - 1)
    return typ == (f"Array<{receiver}>" if form.endswith("index") else receiver)


def summarize(label, inputs, rows, origins):
    statuses, calls = Counter(), Counter()
    sites, paths = Counter(), defaultdict(set)
    digest = sha256()
    for (path, text), (reply, events) in zip(inputs, rows, strict=True):
        statuses[reply[0]] += 1
        digest.update((json.dumps([path, reply, events]) + "\n").encode())
        if reply[0] != "ok":
            continue
        ref = snapshot_fields.Reference(text)
        kinds, values = initializers(ref)
        params = parameters(ref)
        seen = {}
        for event in events:
            at, receiver, field, result, form, use, target = event
            calls["all"] += 1
            if at is None:
                calls["no_token"] += 1
                continue
            assert ref.items[at][0] == field and ref.targets[at] == target, (path, at)
            if result is None:
                calls["no_type"] += 1
                continue
            assert ref.tree.records[receiver][field] == result
            if at in seen:
                assert seen[at] == event, (path, at, event, seen[at])
                continue
            seen[at] = event
            if form == "id":
                decl = ref.targets[use] - 1
                assert decl >= 0
                form = kinds.get(decl, ref.roles[decl])
            kind = "entity" if receiver in ref.tree.entities else "struct"
            key = ("linked" if target else "lookup", kind, form)
            if origins:
                match = from_signature(ref, params, values, receiver, form, use)
                key += ("signature" if match else "other",)
            sites[key] += 1
            paths[key].add(path)
    print(label, dict(sorted(statuses.items())), digest.hexdigest())
    print("calls", dict(sorted(calls.items())), "sites", sum(sites.values()))
    for key in sorted(sites):
        print(*key, sites[key], len(paths[key]))
    return statuses, sites


def run(root, origins):
    inputs = [*snapshot_ref.files(copy_fields.BASE, 125),
              ("snapshot_fields.program", snapshot_fields.program())]
    if origins:
        inputs.append(("ordered", member_patch.ordered(order_check.program())))
    data = "".join(json.dumps(text) + "\n" for _, text in inputs).encode()
    control = execute(HERE.parent, data)
    previous = None
    for cc in ("gcc", "clang"):
        folder = root / cc
        member_host.build(folder, cc)
        plain = execute(folder, data)
        observed = execute(folder, data, "origins" if origins else "observe")
        for (path, _), a, b, (reply, _) in zip(inputs, control, plain, observed, strict=True):
            assert a == b == [reply, []], (path, a[0], b[0], reply)
        assert previous is None or previous == observed
        previous = observed
    statuses, sites = summarize("files", inputs[:125], observed[:125], origins)
    assert statuses == {"ok": 79, "E_TYPE": 33, "E_UNKNOWN": 11, "E_SYNTAX": 2}
    assert sum(n for k, n in sites.items() if k[:3] == ("linked", "entity", "guard")) == 44
    for i, label in enumerate(("module", "ordered") if origins else ("module",), 125):
        status, _ = summarize(label, [inputs[i]], [observed[i]], origins)
        assert status == {"ok": 1}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--origins", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.origins)
