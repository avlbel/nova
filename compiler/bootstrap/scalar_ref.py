"""String-based recursive checker. Guessing and checking are independent calls."""

from local_ref import Expected as Local, Failure


class Expected(Local):
    def __init__(self, source):
        self.atoms = []
        super().__init__(source)

    def supported(self, x):
        if x.op == "binary":
            return self.supported(x.args[1]) and self.supported(x.args[2])
        if x.op == "unary":
            return x.args[0] in ("!", "-") and self.supported(x.args[1])
        if x.op == "field":
            return x.args[0].op == "id"
        return x.op in ("id", "literal", "string")

    def guess(self, tree, x, env):
        if x.op == "id":
            (name,) = x.args
            if name not in env:
                raise Failure(2, self.index[x.pos], 0, 0)
            return env[name]
        if x.op == "field":
            base, member = x.args
            obj = self.guess(tree, base, env)
            if obj == "String":
                return "usize"
            return tree.records.get(obj, {}).get(member)
        if x.op == "unary":
            return "bool" if x.args[0] == "!" else "i32"
        if x.op == "string":
            return "String"
        if x.op == "literal":
            return "bool" if x.args[0] in ("true", "false") else None
        op, left, right = x.args
        if op in ("+", "-", "*", "/", "%"):
            return self.guess(tree, left, env) or self.guess(tree, right, env)
        return "bool"

    def scalar(self, tree, x, want, env):
        def read(expr, hint):
            return self.scalar(tree, expr, hint, env)

        at = self.index[x.pos]
        if x.op == "binary":
            op, left, right = x.args
            if op in ("||", "&&"):
                read(left, "bool")
                read(right, "bool")
                t = "bool"
            else:
                numeric = op in ("+", "-", "*", "/", "%")
                hint = (
                    self.guess(tree, left, env)
                    or self.guess(tree, right, env)
                    or (want if numeric else None)
                )
                lhs = read(left, hint)
                equality = op in ("==", "!=")
                if lhs == "String" and not equality:
                    raise Failure(12, at, 0, 0)
                read(right, lhs)
                if lhs not in ("i32", "usize") and not (
                    equality and lhs in ("String", "bool")
                ):
                    raise Failure(11, at, 0, 0)
                t = lhs if numeric else "bool"
        elif x.op == "unary":
            op, arg = x.args
            t = "bool" if op == "!" else "i32"
            if op == "-" and arg.op == "literal" and arg.args[0] == "2147483648":
                self.atoms.append(1)
            else:
                read(arg, t)
        elif x.op == "field":
            base, member = x.args
            obj = read(base, None)
            t = self.guess(tree, x, env)
            if not t or (obj == "String" and member not in ("len", "byte_len")):
                site = next(
                    i + 1
                    for i in range(self.index[base.pos] + 1, len(self.items))
                    if self.items[i][0] == "."
                )
                assert self.items[site][0] == member
                raise Failure(13 if obj == "String" else 3, at, 0, site)
        elif x.op == "literal" and x.args[0].isdecimal():
            word = x.args[0]
            t = "usize" if want == "usize" else "i32"
            if len(word) > 100 or int(word) >= 1 << (64 if t == "usize" else 31):
                raise Failure(10, at, 0, 0)
        else:
            t = self.guess(tree, x, env)
        if want and want != t:
            raise Failure(4, at, self.types[want], self.types[t])
        self.atoms.append(self.types[t])
        return t
