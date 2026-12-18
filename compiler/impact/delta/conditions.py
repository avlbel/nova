"""Conservative candidates from paired return paths. No target code is executed."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.guards.extract import INPUT, Unsupported, pure
from intervals01 import ranged
from nova01 import Compiler, Error


def expression(node, env):
    """Expand immutable aliases. Retain the site of each possibly trapping operation."""
    if node.op == "binary" and node.args[0] in ("+", "-", "*", "/", "%"):
        op, lhs, rhs = node.args
        a, b = expression(lhs, env), expression(rhs, env)
        if len(a) + len(b) > 1024:
            raise Unsupported("return expression budget")
        total = op in ("/", "%") and rhs.op == "literal" and rhs.args[0].isdigit() and int(rhs.args[0]) > 0
        site = "" if total else "@" + node.pos
        return f"({a} {op}{site} {b})"
    return pure(node, env).text


def leaves(text, target):
    compiler = Compiler(text)
    compiler.build(library=True)
    if compiler.records or compiler.entities or target not in compiler.fns:
        raise Unsupported("missing target or unsupported module")
    _, params, result, body = compiler.fns[target]
    if list(params.values()) != ["usize"] or result != "usize":
        raise Unsupported("expected (usize) -> usize")
    paths = []
    remaining = 256

    def visit(block, env, live):
        nonlocal remaining
        for stmt in block:
            remaining -= len(live)
            if remaining < 0:
                raise Unsupported("target path budget")
            if stmt.op == "let":
                name, annotation, value = stmt.args
                if ranged(annotation):
                    raise Unsupported("possible range write trap at " + stmt.pos)
                env[name] = pure(value, env)
            elif stmt.op == "return":
                signature = expression(stmt.args[0], env)
                paths.extend((terms, signature) for terms in live)
                return []
            elif stmt.op == "if":
                cond, yes, no = stmt.args
                guard = pure(cond, env)
                branch = visit(yes, env.copy(), [(*ts, guard) for ts in live])
                other = visit(no, env.copy(), [(*ts, guard.negate()) for ts in live])
                live = branch + other
                if not live:
                    break
            else:
                raise Unsupported("unsupported target statement " + stmt.op)
        return live

    if visit(body, {next(iter(params)): INPUT}, [()]) or not paths:
        raise Unsupported("incomplete return")
    return paths


@dataclass
class Delta:
    regions: list
    reason: str = ""

    def probe(self, arg):
        """Return membership and the number of guard expressions actually tested."""
        if self.reason:
            raise ValueError(self.reason)
        if type(arg) is not int or not 0 <= arg < 2**64:
            raise ValueError("usize input required")
        count = 0
        for terms, _, _ in self.regions:
            for term in terms:
                count += 1
                if not term.value(arg):
                    break
            else:
                return True, count
        return False, count

    def matches(self, arg):
        return self.probe(arg)[0]

    def summary(self):
        if self.reason:
            return dict(status="unknown", reason=self.reason)
        return dict(status="candidates", regions=[
            dict(when=" && ".join(t.text for t in terms) or "true", before=a, after=b)
            for terms, a, b in self.regions])


def intersection(terms):
    # These conditions are total. Only eliminate textual duplicates and complements.
    unique = {}
    for term in terms:
        text = term.text
        if "!" + text in unique or (text.startswith("!") and text[1:] in unique):
            return None
        unique[text] = term
    return tuple(unique.values())


def compare(before, after, target):
    try:
        old, new = (leaves(src, target) for src in (before, after))
        if len(old) * len(new) > 256:
            raise Unsupported("target path pair budget")
        regions = []
        for p, a in old:
            for q, b in new:
                if a != b:
                    terms = intersection(p + q)
                    if terms is not None:
                        regions.append((terms, a, b))
        return Delta(regions)
    except Error as err:
        return Delta([], f"{err.code} at {err.pos}")
    except Unsupported as err:
        return Delta([], str(err))
    except RecursionError:
        return Delta([], "recursion limit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("target")
    args = parser.parse_args()
    delta = compare(args.before.read_text(), args.after.read_text(), args.target)
    print(json.dumps(delta.summary(), indent=2))
    sys.exit(int(bool(delta.reason)))
