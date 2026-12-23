"""Oracle with copied lexical environments, string types and recursive blocks."""

import projection_check as base
from bind_child import outcome


class Failure(Exception):
    pass


def profile(body, supported=None):
    for stmt in body:
        if stmt.op not in ("let", "var", "if", "return"):
            return False
        if stmt.op == "if":
            expr, yes, no = stmt.args
            if not (profile(yes, supported) and profile(no, supported)):
                return False
        elif stmt.op == "return":
            (expr,) = stmt.args
            if expr is None:
                continue
        else:
            _, hint, expr = stmt.args
            if hint and not hint.isidentifier():
                return False
        if supported:
            if not supported(expr):
                return False
            continue
        if expr.op in ("id", "literal"):
            continue
        if expr.op != "field" or expr.args[0].op != "id":
            return False
    return True


class Expected(base.Expected):
    supported = None

    def decision(self, tree, name):
        site, params, result, body = tree.functions[name]
        if not profile(body, self.supported):
            return base.OUTSIDE
        if self.supported:
            if any(t.startswith("&") for t in params.values()):
                return base.OUTSIDE
            self.types["String"] = 4
        self.types["void"] = 0

        def value(expr, want, env):
            if self.supported:
                return self.scalar(tree, expr, want, env)
            first = self.index[expr.pos]
            if expr.op == "literal":
                text = expr.args[0]
                if text in ("true", "false"):
                    actual = "bool"
                else:
                    actual = "usize" if want == "usize" else "i32"
                    if len(text) > 100 or int(text) >= 1 << (
                        64 if actual == "usize" else 31
                    ):
                        raise Failure(10, first, 0, 0)
            else:
                base_expr = expr if expr.op == "id" else expr.args[0]
                (key,) = base_expr.args
                start = self.index[base_expr.pos]
                if key not in env:
                    raise Failure(2, start, 0, 0)
                actual = env[key]
                if actual not in self.types:
                    raise Failure(*base.OUTSIDE)
                if expr.op == "field":
                    member = expr.args[1]
                    fields = tree.records.get(actual, {})
                    if member not in fields:
                        index = next(
                            i + 1
                            for i in range(start + 1, len(self.items))
                            if self.items[i][0] == "."
                        )
                        assert self.items[index][0] == member
                        raise Failure(3, first, 0, index)
                    actual = fields[member]
            if want and actual != want:
                raise Failure(4, first, self.types[want], self.types[actual])
            return actual

        def block(body, outer):
            env = outer.copy()
            exits = False
            for stmt in body:
                pos = self.index[stmt.pos]
                if exits:
                    raise Failure(8, pos, 0, 0)
                if stmt.op in ("let", "var"):
                    key, hint, expr = stmt.args
                    if key in env:
                        raise Failure(6, pos, 0, pos + 1)
                    if not self.supported and hint == "String":
                        raise Failure(*base.OUTSIDE)
                    if hint and hint not in self.types:
                        raise Failure(7, pos, 0, pos + 3)
                    env[key] = value(expr, hint, env)
                elif stmt.op == "if":
                    cond, yes, no = stmt.args
                    value(cond, "bool", env)
                    a = block(yes, env)
                    b = block(no, env)
                    exits = a and b
                else:
                    (expr,) = stmt.args
                    if expr is None:
                        if result != "void":
                            raise Failure(4, pos, self.types[result], 0)
                    else:
                        value(expr, result, env)
                    exits = True
            return exits

        try:
            if not block(body, params) and result != "void":
                raise Failure(9, self.index[site], 0, 0)
        except Failure as err:
            return err.args
        return (1, self.index[site] + 1, self.types[result], self.types[result])

    def compare(self, source, rows):
        if any(r[0] == 5 for r in rows):
            return "mixed"
        expected = None
        names = {v: k for k, v in self.types.items()}
        for kind, at, want, detail in rows:
            if kind in (0, 1):
                continue
            word, pos = self.items[at]
            other = self.items[detail][0] if kind in (3, 6, 7, 13) else ""
            if kind == 4:
                message = f"expected {names[want]}, got {names[detail]}"
            else:
                message = {
                    2: "unknown variable " + word,
                    3: "unknown field " + other,
                    6: "shadowing " + other,
                    7: "invalid type " + other,
                    8: "unreachable statement",
                    9: "missing return",
                    10: "literal out of range",
                    11: "invalid operands",
                    12: "strings support == and !=",
                    13: "unknown string field " + other,
                    14: "bad record fields " + word,
                }[kind]
            expected = ["E_TYPE", pos, message, ()]
            break
        for ir in (False, True):
            got = outcome(source, ir)
            assert got == expected if expected else got[0] == "ok", (
                source[:480],
                ir,
                expected,
                got,
            )
        return "error" if expected else "ok"
