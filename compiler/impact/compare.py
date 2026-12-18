"""Experimental Nova 0.1 revision comparison. No generated code is executed."""
import argparse
import hashlib
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nova01 import Compiler, Error
from syntax01 import Node


def shape(x):
    """Ignore coordinates. Preserve declaration order, including field order."""
    if isinstance(x, Node):
        return x.op, shape(x.args)
    if isinstance(x, dict):
        return tuple((name, shape(v)) for name, v in x.items())
    if isinstance(x, (tuple, list)):
        return tuple(map(shape, x))
    return x


def calls(x):
    if isinstance(x, Node):
        if x.op == "call" and x.args[0].op == "id":
            yield x.args[0].args[0]
        yield from calls(x.args)
    elif isinstance(x, (tuple, list)):
        for child in x:
            yield from calls(child)


def snapshot(text):
    digest = hashlib.sha256(text.encode()).hexdigest()
    try:
        comp = Compiler(text)
        comp.build(library=True)
    except Error as exc:
        return {"sha256": digest, "error": {"code": exc.code, "site": exc.pos,
                                           "message": exc.message}}
    return {
        "sha256": digest, "error": None, "info": comp.info,
        "types": (shape(comp.records), sorted(comp.entities)),
        "bodies": {k: shape(row[1:]) for k, row in comp.fns.items()},
        "calls": {k: set(calls(row[3])) & comp.fns.keys() for k, row in comp.fns.items()},
    }


def fields(a, b):
    if a is None:
        return {"event": "added", "after": b}
    if b is None:
        return {"event": "removed", "before": a}
    return {k: [a.get(k), b.get(k)] for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)}


def compare(a, b):
    result = {"before": a["sha256"], "after": b["sha256"]}
    if a["error"] or b["error"]:
        return dict(result, status="unknown", review=None, facts=None,
                    errors={"before": a["error"], "after": b["error"]})
    names = sorted(a["info"].keys() | b["info"].keys())
    edited = [k for k in names if a["bodies"].get(k) != b["bodies"].get(k)]
    facts = {k: diff for k in names if (diff := fields(a["info"].get(k), b["info"].get(k)))}
    reverse = defaultdict(set)
    for rev in (a, b):
        for caller, targets in rev["calls"].items():
            for target in targets:
                reverse[target].add(caller)
    types_changed = a["types"] != b["types"]
    paths = {k: [k] for k in (names if types_changed else edited)}
    todo = deque(paths)
    while todo:
        key = todo.popleft()
        for caller in sorted(reverse[key]):
            if caller not in paths:
                paths[caller] = [*paths[key], caller]
                todo.append(caller)
    return dict(result, status="compared", edited=edited, types_changed=types_changed,
                facts=facts, review=paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--example")
    args = parser.parse_args()
    if args.example:
        from impact.samples import examples
        pairs = examples()
        if args.files or args.example not in pairs:
            parser.error("choose one example from " + ", ".join(pairs))
        texts = pairs[args.example]
    else:
        if len(args.files) != 2:
            parser.error("pass two UTF-8 Nova sources or --example NAME")
        texts = [f.read_bytes().decode("utf-8") for f in args.files]
    result = compare(*(snapshot(s) for s in texts))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(result["status"] == "unknown")


if __name__ == "__main__":
    sys.exit(main())
