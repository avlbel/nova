"""Isolated scalar lowering for A7. The normal checker still visits both branches."""
from pathlib import Path
import sys

COMPILER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(COMPILER))
from compiler01 import Compiler, Error, Function, Node, simple
from diagnostics01 import all_nodes
import stream01

MODES = ("plain", "update", "logic", "both")


def path(x):
    if x.op == "id":
        return x.args
    if x.op == "field" and x.args[0].op == "id":
        return x.args[0].args + (x.args[1],)
    return ()


def increment(stmt):
    """Match the shape only. The destination type is resolved at the condition."""
    if stmt.op != "if":
        return None
    expr, yes, no = stmt.args
    if no or len(yes) != 1 or yes[0].op != "assign":
        return None
    dest, rhs = yes[0].args
    if rhs.op == "binary" and rhs.args[0] == "+":
        _, left, right = rhs.args
        if (right.op == "literal" and right.args[0] == "1"
                and path(dest) and path(dest) == path(left)):
            return expr, dest, rhs.pos
    return None


class CountFunction(Function):
    track_statements = True

    def local_type(self, x):
        key = path(x)
        if not key or key[0] in self.exposed or self.moved.get(key[0]):
            return None
        root = self.env.get(key[0])
        if root is None:
            return None
        # No implicit dereference, index, length operation, handle or bounded type.
        return (root.t if len(key) == 1
                else self.comp.records.get(root.t, {}).get(key[1]))

    def pure(self, x):
        if x.op == "literal":
            return True
        if x.op == "unary":
            return x.args[0] == "!" and self.pure(x.args[1])
        if x.op == "binary":
            op, a, b = x.args
            return (op in ("&&", "||", "==", "!=", "<", "<=", ">", ">=")
                    and self.pure(a) and self.pure(b))
        return self.local_type(x) in simple

    def binary(self, x, want):
        op, lhs, rhs = x.args
        if (self.loops and self.comp.mode in ("logic", "both")
                and op in ("&&", "||") and self.pure(x)):
            a = self.value(lhs, "bool")
            b = self.value(rhs, "bool")
            self.comp.effects.append((self.function_name, op, x.pos))
            return self.temp("bool", f"{a.c} {op[0]} {b.c}")
        return super().binary(x, want)

    def condition(self, expr):
        cond, names = super().condition(expr)
        if self.loops and not names and id(expr) in self.candidates and self.pure(expr):
            stmt, dest, site = self.candidates[id(expr)]
            if self.local_type(dest) == "usize":
                place = self.place(dest)
                if place.writable and place.via not in self.params:
                    self.pending_counts.append((stmt, len(self.lines), place.c, cond.c, site))
        return cond, names

    def lower(self, body):
        self.candidates, self.pending_counts, self.exposed = {}, [], set()
        for x in all_nodes(body):
            if x.op == "unary" and x.args[0].startswith("&"):
                self.exposed.update(y.args[0] for y in all_nodes(x.args[1]) if y.op == "id")
            if self.comp.mode in ("update", "both"):
                match = increment(x)
                if match is not None:
                    expr, dest, site = match
                    self.candidates[id(expr)] = x, dest, site
        if not self.block(body, set()) and self.result != "void":
            raise Error(self.comp.fns[self.function_name][0], "missing return")
        # Only rewrite fully checked, disjoint statements. No C text matching.
        for stmt, start, dst, flag, site in self.pending_counts:
            _, end = self.statement_lines[id(stmt)]
            delta = f"((size_t){flag})"
            self.lines[start] = f'check({dst}<=SIZE_MAX-{delta},"overflow","{site}");'
            self.lines[start + 1] = f"{dst}+={delta};"
            self.lines[start + 2:end] = [""] * (end - start - 2)
            self.comp.effects.append((self.function_name, "increment", site))


def shallow(functions):
    """Bound the extra Python frames before visiting any statement in the candidate."""
    limit = min(64, sys.getrecursionlimit() // 12)
    work = [(body, 0) for _, _, _, body in functions.values()]
    while work:
        item, depth = work.pop()
        if isinstance(item, Node):
            if depth >= limit:
                return False
            work.append((item.args, depth + 1))
        elif isinstance(item, (list, tuple)):
            work.extend((part, depth) for part in item)
    return True


class Candidate(Compiler):
    def __init__(self, source, mode):
        if mode not in MODES:
            raise ValueError(mode)
        super().__init__(source)
        self.mode = mode
        self.effects = []
        if mode != "plain" and shallow(self.fns):
            self.checked_function = self.with_counts

    def with_counts(self, k, params, ret, body):
        f = CountFunction(self, k, params, ret)
        f.lower(body)
        return f


def generate(source, mode):
    comp = Candidate(source, mode)
    unit = comp.build(library=True)
    stream01.validate(comp.program)
    return comp, stream01.executable(unit).encode()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in MODES:
        raise SystemExit("python3 -BS candidate.py plain|update|logic|both SOURCE")
    _, name, src = sys.argv
    try:
        _, code = generate(Path(src).read_text(encoding="utf-8"), name)
    except (Error, OSError, UnicodeError) as e:
        print(f"{src}: {e}", file=sys.stderr)
        sys.exit(1)
    sys.stdout.buffer.write(code)
