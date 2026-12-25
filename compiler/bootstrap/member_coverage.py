"""Count distinct source fields actually queried by the installed B4 checker."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import copy_fields
import member_host
import snapshot_fields
import snapshot_ref

HERE = Path(__file__).resolve().parent
PROBE = (HERE / "member_observe.py").read_text()


def execute(folder, data, observe=False):
    mode = "observe" if observe else "plain"
    cmd = [sys.executable, "-S", "-c", PROBE, mode]
    p = sp.run(cmd, input=data, capture_output=True, cwd=folder, timeout=180,
               env=dict(os.environ, PYTHONHASHSEED="0"))
    assert not p.returncode and not p.stderr, (folder.name, p.stderr[-700:])
    return [json.loads(row) for row in p.stdout.splitlines()]


def initializers(ref):
    kinds = {}

    def visit(body):
        for s in body:
            if s.op in ("if", "while", "loop"):
                visit(s.args[1])
                visit(s.args[2])
            elif s.op in ("let", "var"):
                _, annotation, expr = s.args
                kinds[ref.indices[s.pos] + 1] = s.op + "/" + ("typed" if annotation else expr.op)

    for _, _, _, body in ref.tree.functions.values():
        visit(body)
    return kinds


def summarize(label, inputs, rows):
    statuses, calls = Counter(), Counter()
    sites, paths = Counter(), defaultdict(set)
    digest = sha256()
    for (path, text), (reply, events) in zip(inputs, rows, strict=True):
        statuses[reply[0]] += 1
        digest.update((json.dumps([path, reply, events]) + "\n").encode())
        if reply[0] != "ok":
            continue
        ref = snapshot_fields.Reference(text)
        kinds = initializers(ref)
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
            sites[key] += 1
            paths[key].add(path)
    print(label, dict(sorted(statuses.items())), digest.hexdigest())
    print("calls", dict(sorted(calls.items())), "sites", sum(sites.values()))
    for key in sorted(sites):
        print(*key, sites[key], len(paths[key]))
    return statuses, sites


def run(root):
    inputs = [*snapshot_ref.files(copy_fields.BASE, 125),
              ("snapshot_fields.program", snapshot_fields.program())]
    data = "".join(json.dumps(text) + "\n" for _, text in inputs).encode()
    control = execute(HERE.parent, data)
    previous = None
    for cc in ("gcc", "clang"):
        folder = root / cc
        member_host.build(folder, cc)
        plain = execute(folder, data)
        observed = execute(folder, data, True)
        for (path, _), a, b, (reply, _) in zip(inputs, control, plain, observed, strict=True):
            assert a == b == [reply, []], (path, a[0], b[0], reply)
        assert previous is None or previous == observed
        previous = observed
    statuses, sites = summarize("files", inputs[:-1], observed[:-1])
    assert statuses == {"ok": 79, "E_TYPE": 33, "E_UNKNOWN": 11, "E_SYNTAX": 2}
    assert sites["linked", "entity", "guard"] == 44
    summarize("module", inputs[-1:], observed[-1:])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
