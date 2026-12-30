"""Nova 0.1 lexer and expression parser. Preserve source positions for diagnostics."""

import re
from dataclasses import dataclass


class Error(ValueError):
    def __init__(self, pos, message, code="E_TYPE", *, related=()):
        self.pos, self.code, self.message = pos, code, message
        self.related = related
        super().__init__(f"{pos}: {code}: {message}")


@dataclass
class Node:
    pos: str
    op: str
    args: tuple

    def names(self):
        if self.op == "id":
            yield self.args[0]

        def walk(a):
            if isinstance(a, Node):
                yield from a.names()
            elif isinstance(a, (list, tuple)):
                for x in a:
                    yield from walk(x)

        yield from walk(self.args)


prec = {
    op: i
    for i, group in enumerate(["||", "&&", "== !=", "< > <= >=", "+ -", "* / %"], 1)
    for op in group.split()
}
simple = {"i32", "bool", "usize"}
generic = {"Array", "Link", "Pool", "Store"}
reserved = (
    set(
        "struct entity none fn let var return if else while loop break continue true false mut void".split()
    )
    | {"String"}
    | simple
    | generic
)
ident = r"[a-zA-Z_][a-zA-Z_0-9]*"
_ordinary = (
    r"//.*|[ \t]+|"
    + ident
    + r"|[0-9]+|->|==|!=|<=|>=|&&|\|\||[(){}\[\]<>:,.=+*/%!&-]|."
)

tokens = re.compile(r'"(?:[^"\\]|\\.)*"|' + _ordinary)
_tail = re.compile(_ordinary)


def _escaped_row(row):
    for match in tokens.finditer(row):
        yield match
        if match[0] == '"':
            # No unescaped quote follows. Starting again at any of the
            # remaining escaped quotes cannot find a closer either.
            yield from _tail.finditer(row, match.end())
            return


class Parser:
    def __init__(self, text):
        self.items = []
        depth = 0
        for line, row in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
            # A second failed opener requires an escaped quote.
            spans = _escaped_row(row) if '\\"' in row else tokens.finditer(row)
            for m in spans:
                t = m[0]
                if t.startswith("//") or t[0] in " \t":
                    continue
                depth += (t in ("(", "[")) - (t in (")", "]"))
                self.items.append((t, f"{line}:{m.start()+1}"))
            if not depth:
                self.items.append(("\n", f"{line}:{len(row)+1}"))
        self.items.append(("", "EOF"))
        self.i = 0
        self.entities = set()
        self.records = {}
        self.record_positions = {}
        self.functions = {}

    @property
    def tok(self):
        return self.items[self.i][0]

    @property
    def pos(self):
        return self.items[self.i][1]

    def fail(self, msg):
        raise Error(self.pos, msg, "E_SYNTAX")

    def take(self):
        t = self.tok
        if not t:
            self.fail("unexpected end")
        self.i += 1
        return t

    def eat(self, t):
        if self.tok == t:
            self.take()
            return True
        return False

    def need(self, t):
        if not self.eat(t):
            self.fail(f"expected {t!r}, got {self.tok!r}")

    def name(self):
        if not re.fullmatch(ident, self.tok) or self.tok in reserved:
            self.fail("expected name")
        return self.take()

    def lines(self):
        while self.eat("\n"):
            pass

    def end(self):
        if self.tok not in ("", "}"):
            self.need("\n")
        self.lines()

    def typ(self):
        if self.eat("&"):
            return ("&mut " if self.eat("mut") else "&") + self.typ()
        if self.tok == "int" and self.items[self.i+1][0] == "[":
            pos = self.pos
            self.take()
            self.take()

            def number():
                token = self.take()
                if not token.isdecimal() or len(token) > 100 or int(token) >= 2**64:
                    raise Error(pos, "expected usize bound", "E_RANGE_TYPE")
                return int(token)

            low = number()
            self.need(".")
            self.need(".")
            high = number()
            self.need("]")
            if low > high:
                raise Error(pos, "empty integer range", "E_RANGE_TYPE")
            return f"int[{low}..{high}]"
        if self.tok in generic:
            name = self.take()
            self.need("<")
            arg = self.typ()
            if self.tok == ">=":
                self.items[self.i] = ("=", self.pos)
            else:
                self.need(">")
            return name + "<" + arg + ">"
        t = self.take() if self.tok in simple or self.tok == "String" else self.name()
        return t + "?" if self.eat("?") else t

    def fields(self, stop, record=False):
        result = {}
        if record:
            self.lines()
        if not self.eat(stop):
            while True:
                k = self.name()
                if k in result:
                    self.fail("duplicate " + k)
                self.need(":")
                result[k] = self.typ()
                if record:
                    self.end()
                if self.eat(stop):
                    break
                if not record:
                    self.need(",")
        return result

    def parse(self):
        self.lines()
        while self.tok:
            p = self.pos
            kind = self.take()
            name = self.name()
            if name in self.records or name in self.functions:
                self.fail("duplicate " + name)
            if kind in ("struct", "entity"):
                if kind == "entity":
                    self.entities.add(name)
                self.need("{")
                self.record_positions[name] = p
                self.records[name] = self.fields("}", True)
            elif kind == "fn":
                self.need("(")
                params = self.fields(")")
                result = self.typ() if self.eat("->") else "void"
                self.functions[name] = (p, params, result, self.block())
            else:
                self.fail("expected fn, struct or entity")
            self.end()
        return self

    def block(self):
        self.need("{")
        self.lines()
        body = []
        while not self.eat("}"):
            p, t = self.pos, self.tok
            if t in ("var", "let"):
                self.take()
                k = self.name()
                typ = self.typ() if self.eat(":") else None
                self.need("=")
                args = (k, typ, self.expr())
            elif t in ("while", "loop", "if"):
                self.take()
                cond = self.expr(condition=True) if t != "loop" else None
                b = self.block()
                other = self.block() if t == "if" and self.eat("else") else []
                args = (cond, b, other)
            elif t == "return":
                self.take()
                args = (None if self.tok in ("\n", "}") else self.expr(),)
            elif t in ("break", "continue"):
                self.take()
                args = ()
            else:
                x = self.expr()
                if self.eat("="):
                    t = "assign"
                    args = (x, self.expr())
                elif x.op == "call":
                    t = "do"
                    args = (x,)
                else:
                    self.fail("expected assignment or call")
            body.append(Node(p, t, args))
            self.end()
        return body

    def expr(self, level=1, condition=False):
        p, t = self.pos, self.tok

        def node(op, *args):
            return Node(p, op, args)

        if condition and self.eat("let"):
            binding = self.name()
            self.need("=")
            x = node("bind", binding, self.expr(7, True))
        elif self.eat("none"):
            x = node("none")
        elif self.eat("("):
            x = self.expr()
            self.need(")")
        elif t in ("-", "!", "&"):
            self.take()
            if t == "&" and self.eat("mut"):
                t = "&mut "
            x = node("unary", t, self.expr(7, condition))
        elif t in generic:
            typ = self.typ()
            self.need("(")
            x = node("init", typ, self.expr()) if t == "Store" else node("init", typ)
            self.need(")")
        elif t.startswith('"'):
            import json
            try:
                raw = json.loads(t).encode("utf-8")
            except (ValueError, UnicodeError):
                self.fail("invalid UTF-8 string literal")
            self.take()
            x = node("string", raw)
        elif t.isdecimal() or t in ("true", "false"):
            x = node("literal", self.take())
        else:
            k = self.name()
            if not condition and self.eat("{"):
                fields = []
                self.lines()
                if not self.eat("}"):
                    while True:
                        key = self.name()
                        self.need(":")
                        fields.append((key, self.expr()))
                        self.lines()
                        if self.eat("}"):
                            break
                        self.need(",")
                        self.lines()
                x = node("record", k, fields)
            else:
                x = node("id", k)
        while True:
            if self.eat("."):
                x = node("field", x, self.name())
            elif self.eat("["):
                x = node("index", x, self.expr())
                self.need("]")
            elif self.eat("("):
                args = []
                if not self.eat(")"):
                    while True:
                        args.append(self.expr())
                        if self.eat(")"):
                            break
                        self.need(",")
                x = node("call", x, args)
            else:
                break
        comparison = False
        while prec.get(self.tok, 0) >= level:
            op = self.take()
            if prec[op] in (3, 4):
                if comparison:
                    self.fail("chained comparison")
                comparison = True
            x = node("binary", op, x, self.expr(prec[op] + 1, condition))
        return x
