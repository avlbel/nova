"""Finite two-revision checks for pure Nova 0.1 libraries. No cross-request state."""
import argparse
from collections import defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, Failure, compile_one, contract, load, observe, parse
from impact.checked import Checked
from impact.compare import shape
from impact.recheck import compact
from syntax01 import Error, Node

OPS = frozenset(("let", "if", "return", "call", "binary", "unary", "literal", "id"))
STATUS = ("matches-on-domain", "violation", "unknown")


def edges(module):
    """Check all definitions, not just entries. No partial graph is usable."""
    graph = {}
    if module.records or module.entities:
        raise Failure("unsupported declarations")
    for name, (_, params, ret, body) in module.fns.items():
        if ret != "usize" or any(t != "usize" for t in params.values()):
            raise Failure("unsupported signature: " + name)
        children = graph[name] = set()
        todo = list(body)
        while todo:
            x = todo.pop()
            if isinstance(x, (tuple, list)):
                todo.extend(x)
            elif isinstance(x, Node):
                if x.op not in OPS:
                    raise Failure("unsupported operation: " + x.op)
                if x.op == "unary" and x.args[0] not in ("-", "!"):
                    raise Failure("unsupported unary operation")
                if x.op == "let" and x.args[1] not in (None, "usize", "bool", "i32"):
                    raise Failure("unsupported local type")
                if x.op == "call":
                    head = x.args[0]
                    if head.op != "id" or head.args[0] not in module.fns:
                        raise Failure("unresolved call")
                    children.add(head.args[0])
                todo.extend(x.args)
    return graph


def differences(before, after):
    """Parameter order matters. Positions are part of the trap contract."""
    for name in sorted(before.keys() | after.keys()):
        if name not in before:
            yield name, "added"
        elif name not in after:
            yield name, "removed"
        else:
            _, a, r, body = before[name]
            _, b, s, new = after[name]
            if (tuple(a.items()), r) != (tuple(b.items()), s):
                yield name, "signature"
            elif body != new:
                yield name, "position" if shape(body) == shape(new) else "body"


def routes(edits, graphs):
    reverse = defaultdict(set)
    for graph in graphs:
        for parent, children in graph.items():
            for child in children:
                reverse[child].add(parent)
    # Store one tree of shortest reasons; materialize paths only for requested checks.
    first = dict.fromkeys(edits)
    todo = deque(first)
    while todo:
        current = todo.popleft()
        for parent in sorted(reverse[current]):
            if parent not in first:
                first[parent] = current
                todo.append(parent)
    return first


def plan(modules, graphs, jobs, reuse_values):
    edits = dict(differences(*(m.fns for m in modules)))
    first = routes(edits, graphs)
    # A nearby position shift must not hide a different body farther upstream.
    structural = (routes((k for k, kind in edits.items() if kind != "position"), graphs)
                  if reuse_values else first)
    entries = {}
    for job in jobs:
        name = job.entry
        for rev in modules:
            if name not in rev.fns or len(rev.fns[name][1]) != 1:
                raise Failure("expected unary entry in both versions: " + name)
        if name not in first:
            entries[name] = dict(action="reuse", reason="unchanged closure")
            continue
        path = [name]
        links = structural if name in structural else first
        while links[path[-1]] is not None:
            path.append(links[path[-1]])
        action = "repeat" if name in structural else "if-numeric"
        entries[name] = dict(action=action, reason=edits[path[-1]], path=path)
    return dict(edits=edits, entries=entries)


def observe_all(modules, jobs, selection, cost, full):
    """Separate binaries per version, no executable or verdict loaded from a cache."""
    names = [j.entry for j in jobs]
    current = {}
    reused = []
    with tempfile.TemporaryDirectory() as work:
        for side, module in enumerate(modules):
            selected = []
            for i, job in enumerate(jobs):
                action = selection[job.entry]["action"]
                if side and not full and (action == "reuse" or (
                    action == "if-numeric" and all(type(x) is int for x in prior[job.entry])
                )):
                    reused.append(job.entry)
                else:
                    selected.append((i, job))
            if selected:
                exe = Path(work) / ("after" if side else "before")
                compile_one(exe, module, names, cost)
                for i, job in selected:
                    current[job.entry] = observe(exe, i, job.domain, cost)
            if side == 0:
                prior = current.copy()
    return {k: (prior[k], current[k]) for k in names}, reused


def evaluate(raw, request, *, run=False, full=False, reuse_values=False, related=False,
             show=None, cost=None, observations=None):
    if cost is None:
        cost = Cost()
    result = dict(sha256=[sha256(text).hexdigest() for text in raw])
    try:
        if len(raw) != 2 or not isinstance(request, dict) or set(request) != {"checks"}:
            raise Failure("expected two modules and checks")
        jobs = parse(dict(target="unused", checks=request["checks"]))
        modules = [Checked(b.decode("utf-8")) for b in raw]
        graphs = [edges(m) for m in modules]
        info = plan(modules, graphs, jobs, reuse_values)
        if show is not None:
            if run or full or reuse_values or related:
                raise Failure("show is a separate source-only mode")
            if (not isinstance(show, list) or not show
                    or any(not isinstance(name, str) or name not in info["entries"] for name in show)
                    or len(set(show)) != len(show)):
                raise Failure("expected distinct entry names from checks")
            return 0, dict(**result, status="source", related=compact.context(raw, graphs, show))
        if not run:
            return 0, dict(**result, status="plan", **info)
        values, reused = observe_all(modules, jobs, info["entries"], cost, full)
        checks = [dict(**j.request(), **contract(j, *values[j.entry])) for j in jobs]
        if observations is not None:
            observations.update(values)
        code = max(STATUS.index(r["status"]) for r in checks)
        result.update(status=STATUS[code], plan=info, reused=reused, checks=checks,
                      builds=cost.builds, launches=cost.launches)
        if related and code == 1:
            roots = [r["entry"] for r in checks if r["status"] == "violation"]
            result["related"] = compact.context(raw, graphs, roots)
        return code, result
    except Failure as exc:
        reason = str(exc)
    except Error as exc:
        reason = str(exc)
    except (OSError, sp.SubprocessError, ValueError, RecursionError, OverflowError):
        reason = "analysis, build or execution failed"
    return 2, dict(**result, status="unknown", reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("request", type=Path)
    parser.add_argument("--run", action="store_true", help="execute trusted sources")
    parser.add_argument("--full", action="store_true", help="repeat every check on both revisions")
    parser.add_argument("--reuse-values", action="store_true",
                        help="also accept all-number observations after position-only edits")
    parser.add_argument("--brief", action="store_true", help="short report next to the request")
    parser.add_argument("--paths", action="store_true", help="show a path from each violation to an edit")
    parser.add_argument("--related", action="store_true", help="include code reachable from violations")
    parser.add_argument("--show", action="extend", nargs="+", metavar="NAME",
                        help="show code reachable from checked entries without execution")
    args = parser.parse_args()
    if args.show is not None and (args.run or args.paths or args.related or args.full or args.reuse_values):
        parser.error("--show cannot be combined with --run, --paths, --related, --full or --reuse-values")
    if (args.paths or args.related) and not (args.brief and args.run):
        parser.error("--paths and --related require --brief --run")
    if args.full and not args.run:
        parser.error("--full requires --run")
    try:
        request = load(args.request.read_text(encoding="utf-8"))
        raw = [args.before.read_bytes(), args.after.read_bytes()]
        code, result = evaluate(raw, request, run=args.run, full=args.full,
                                reuse_values=args.reuse_values, related=args.related, show=args.show)
    except (Failure, OSError, ValueError, RecursionError, OverflowError):
        code, result = 2, dict(status="unknown", reason="invalid request or file")
    if args.brief:
        print(compact.render(result, paths=args.paths))
    else:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return code


if __name__ == "__main__":
    sys.exit(main())
