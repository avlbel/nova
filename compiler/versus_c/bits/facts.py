"""Experimental interval propagation after an independent ordinary word build."""

from intervals01 import FULL
from nova01 import Function
from syntax01 import Error, Node
from versus_c.bits.words import WordCompiler

COUNTS = {"popcount", "leading_zeros", "trailing_zeros"}


def interval(name, incoming):
    """Cover both 32- and 64-bit targets, conditional on successful evaluation."""
    low, high = incoming
    if not 0 <= low <= high <= FULL[1]:
        raise ValueError("invalid input range")
    if name == "popcount":
        return int(low > 0), high.bit_length()
    if name == "leading_zeros":
        return max(0, 32 - high.bit_length()), 64 - low.bit_length()
    if name == "trailing_zeros":
        if high == 0:
            return 32, 64
        return 0, high.bit_length() - 1 if low else 64
    return FULL


def branch(expr, truth, known):
    """Length lower bounds in the selected branch. Never combine alternatives."""
    if not expr or expr.op != "binary":
        return known
    op, a, b = expr.args
    if (truth and op == "&&") or (not truth and op == "||"):
        return branch(b, truth, branch(a, truth, known))
    if op not in ("==", "!=", ">=", ">", "<=", "<"):
        return known
    if a.op == "literal":
        a, b = b, a
        op = {">=": "<=", "<=": ">=", ">": "<", "<": ">"}.get(op, op)
    if not (
        a.op == "field"
        and a.args[1] == "len"
        and a.args[0].op == "id"
        and b.op == "literal"
        and b.args[0].isdecimal()
    ):
        return known
    if not truth:
        op = {"<": ">=", "<=": ">", "!=": "=="}.get(op, None)
    if op not in (">=", ">", "=="):
        return known
    name = a.args[0].args[0]
    value = int(b.args[0]) + int(op == ">")
    if value > known.get(name, (0, None))[0]:
        return known | {name: (value, expr.pos)}
    return known


def index_context(tree, facts, locations):
    if isinstance(tree, Node):
        if tree.op in ("if", "while", "loop"):
            cond, yes, no = tree.args
            index_context(cond, facts, locations)
            index_context(yes, branch(cond, True, facts), locations)
            index_context(no, branch(cond, False, facts), locations)
        else:
            if tree.op == "index" and tree.args[0].op == "id":
                name = tree.args[0].args[0]
                locations[id(tree)] = (name, *facts.get(name, (0, None)))
            index_context(tree.args, facts, locations)
    elif isinstance(tree, (tuple, list)):
        for item in tree:
            index_context(item, facts, locations)


class WordFunction(Function):
    def __init__(self, compiler, name, params, result, body):
        super().__init__(compiler, name, params, result)
        self.trace = dict(calls=[], indices=[])
        self.locations = {}
        index_context(body, {}, self.locations)
        self.proven = {}
        self.after_value = {}

    def call(self, x):
        result = super().call(x)
        head, args = x.args
        if head.op == "id" and "intrinsic" in self.comp.info[head.args[0]]:
            name = head.args[0]
            arg = self.intervals[id(args[0])]
            bound = interval(name, arg)
            self.trace["calls"].append(
                dict(site=x.pos, name=name, input=list(arg), range=list(bound))
            )
            if name in COUNTS:
                self.intervals[id(x)] = bound
                self.proven[id(x)] = (name, bound)
        return result

    def value(self, x, want=None, *, checked_by_callee=False):
        result = super().value(x, want, checked_by_callee=checked_by_callee)
        if id(x) in self.proven:
            # Snapshot ALL earlier trap sites, including evaluation of this
            # index. Only the subsequent check for this exact access can go.
            self.after_value[id(x)] = self.traps
        return result

    def place(self, x):
        result = super().place(x)
        if id(x) not in self.locations:
            return result
        name, lower, condition = self.locations[id(x)]
        key = id(x.args[1])
        if key not in self.proven:
            return result
        line = len(self.lines) - 1
        op, (_, high) = self.proven[key]
        row = dict(
            site=x.pos,
            array=name,
            index=op,
            upper=high,
            length_min=lower,
            condition=condition,
            action="keep",
        )
        if self.params.get(name) != "&Array<usize>":
            row["reason"] = "not-immutable-word-parameter"
        elif lower <= high:
            row["reason"] = "length-not-proved"
        elif (
            self.index_sites.get(line) != id(x)
            or line not in self.fast
            or key not in self.after_value
        ):
            row["reason"] = "no-matching-check"
        else:
            # Reuse the frontend's direct-index line; never rewrite or
            # reorder the index expression, call arguments or loads.
            self.lines[line] = self.fast[line]
            self.traps = self.after_value[key]
            row["action"] = "proved"
        self.trace["indices"].append(row)
        return result


class _Analyzed(WordCompiler):
    def __init__(self, text, mode):
        super().__init__(text, mode)
        self.traces = {}

    def checked_function(self, k, params, ret, body):
        f = WordFunction(self, k, params, ret, body)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        if f.trace["calls"]:
            self.traces[k] = f.trace
        return f


def analyze(text, mode="auto"):
    # Always validate the original first. A tighter interval can make a
    # formerly dynamic check a compile-time error. In that case preserve
    # the complete original compilation, including diagnostics and effects.
    base = WordCompiler(text, mode)
    original = base.build(True)
    if not any("intrinsic" in info for info in base.info.values()):
        return original, base.info
    if base.entities:
        for name in base.program.functions:
            base.info[name]["word_facts"] = {"fallback": "entity-module"}
        return original, base.info
    optimized = _Analyzed(text, mode)
    try:
        code = optimized.build(True)
    except Error as error:
        if error.code != "E_RANGE_WRITE":
            raise
        for name in base.program.functions:
            base.info[name]["word_facts"] = dict(fallback=error.code, site=error.pos)
        return original, base.info
    for name, trace in optimized.traces.items():
        optimized.info[name]["word_facts"] = trace
    return code, optimized.info
