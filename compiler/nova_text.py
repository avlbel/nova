"""Read Nova source and lower structured control flow to a Nova graph."""
from dataclasses import dataclass
import json
import re


TOKEN = re.compile(
    r'(?P<space>[ \t]+|//[^\r\n]*)|(?P<newline>\r\n|[\r\n])|(?P<string>"(?:[^"\\\r\n]|\\[^\r\n])*")'
    r'|(?P<node>@[a-zA-Z_][a-zA-Z_0-9]*)|(?P<word>[a-zA-Z_][a-zA-Z_0-9]*)'
    r'|(?P<symbol>->|==|[(){}:,.=])|(?P<invalid>.)'
)


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    col: int
    start: int

    def fail(self, message):
        raise ValueError(f"{self.line}:{self.col}: {message}")


def tokenize(source):
    stack = []
    line, col = 1, 1
    for match in TOKEN.finditer(source, int(source.startswith("\ufeff"))):
        text = "\n" if match.lastgroup == "newline" else match.group()
        token = Token(match.lastgroup, text, line, col, match.start())
        if token.kind == "invalid":
            token.fail(f"unexpected character {text!r}")
        if text == "(":
            stack.append(token)
        elif text == ")":
            if not stack:
                token.fail("unexpected ')'")
            stack.pop()
        if token.kind == "newline":
            line, col = line + 1, 1
            if not stack:
                yield token
        else:
            col += len(text)
            if token.kind != "space":
                yield token
    if stack:
        stack[-1].fail("unclosed '('")
    yield Token("end", "", line, col, len(source))


@dataclass
class Expr:
    op: str
    at: Token
    args: tuple = ()
    key_prefix: tuple = ()


@dataclass
class Statement:
    kind: str
    at: Token
    expr: Expr = None
    body: tuple = ()
    otherwise: tuple = ()


@dataclass
class Definition:
    name: Token
    params: dict
    result: str
    body: tuple
    reserved: set
    closing_brace: Token


class Parser:
    def __init__(self, source):
        self.tokens = list(tokenize(source))
        self.i = 0

    @property
    def here(self):
        return self.tokens[self.i]

    def take(self):
        token = self.here
        self.i += 1
        return token

    def accept(self, text):
        if self.here.text == text:
            return self.take()
        return None

    def expect(self, text):
        if not self.accept(text):
            self.here.fail(f"expected {text!r}")

    def named(self, kind):
        if self.here.kind != kind:
            self.here.fail(f"expected {kind}")
        return self.take()

    def newlines(self):
        while self.accept("\n"):
            pass

    def program(self):
        functions = {}
        self.newlines()
        while self.here.kind != "end":
            self.expect("fn")
            name = self.named("node")
            if name.text in functions:
                name.fail(f"duplicate function {name.text}")
            self.expect("(")
            params = {}
            if not self.accept(")"):
                while True:
                    p = self.named("word")
                    if p.text in params:
                        p.fail(f"duplicate parameter {p.text}")
                    self.expect(":")
                    params[p.text] = self.named("word").text
                    if self.accept(")"):
                        break
                    self.expect(",")
            result = self.named("word").text if self.accept("->") else "Unit"
            first = self.i
            body = self.block()
            reserved = {t.text for t in self.tokens[first:self.i] if t.kind == "node"}
            functions[name.text] = Definition(name, params, result, body, reserved, self.tokens[self.i - 1])
            if self.here.kind != "end":
                self.expect("\n")
            self.newlines()
        return functions

    def block(self):
        self.expect("{")
        statements = []
        self.newlines()
        while not self.accept("}"):
            if self.here.kind == "end":
                self.here.fail("expected '}' before end of file")
            statements.append(self.statement())
            if self.here.text != "}":
                self.expect("\n")
            self.newlines()
        return tuple(statements)

    def statement(self):
        start = self.here
        if self.accept("break"):
            return Statement("break", start)
        if self.accept("loop"):
            return Statement("loop", start, body=self.block())
        if self.accept("if"):
            test = self.expression()
            yes = self.block()
            end = self.i
            self.newlines()
            if self.accept("else"):
                no = self.block()
            else:
                self.i = end
                no = ()
            return Statement("if", start, test, yes, no)
        if self.accept("return"):
            value = None if self.here.text in ("\n", "}") else self.expression()
            return Statement("return", start, value)
        if start.kind == "node" and self.tokens[self.i + 1].text == ":":
            self.take()
            self.take()
            expr = self.expression()
            if expr.op not in ("console.print_line", "audit.print_line"):
                start.fail("a statement label currently requires console.print_line or audit.print_line")
            return Statement("label", start, expr)
        if start.kind == "node" and self.tokens[self.i + 1].text == "=":
            self.take()
            self.expect("=")
            return Statement("bind", start, self.expression())
        return Statement("expr", start, self.expression())

    def expression(self):
        left = self.postfix()
        equals = self.accept("==")
        if equals:
            return Expr("eq", equals, (left, self.postfix()))
        return left

    def postfix(self):
        expr = self.primary()
        while self.accept("."):
            at = self.named("word")
            if at.text != "name":
                at.fail(f"unknown property {at.text}")
            expr = Expr("key.name", at, (expr,))
        return expr

    def call(self, op, at):
        self.expect("(")
        args = []
        if not self.accept(")"):
            while True:
                args.append(self.expression())
                if self.accept(")"):
                    break
                self.expect(",")
        return Expr(op, at, tuple(args))

    def primary(self):
        t = self.here
        if self.accept("("):
            expr = self.expression()
            self.expect(")")
            return expr
        if t.kind == "string":
            return Expr("text", self.take())
        if t.kind == "node":
            self.take()
            if self.here.text == "(":
                return self.call("call", t)
            return Expr("ref", t)
        if t.kind == "word":
            self.take()
            if t.text == "Key" and self.here.text == ".":
                dot = self.take()
                member = self.take() if self.here.kind == "string" else self.named("word")
                return Expr("key", member, key_prefix=(t, dot))
            if t.text in ("console", "keyboard", "audit") and self.here.text == ".":
                member = self.tokens[self.i + 1]
                if member.text != "name":
                    self.take()
                    self.named("word")
                    op = t.text + "." + member.text
                    if op not in ("keyboard.read", "console.print_line", "audit.print_line"):
                        member.fail(f"unknown operation {op}")
                    return self.call(op, t)
            return Expr("param", t)
        t.fail("expected expression")


# Each pending edge is a (mapping, port) pair. Its destination becomes known
# when the next control node is added. A branch can leave several pending edges.
def connect(pending, target):
    for ports, port in pending:
        ports[port] = target


AUTO = {"keyboard.read": "read", "console.print_line": "print", "audit.print_line": "audit", "if": "branch",
        "eq": "cmp", "key.name": "label", "return": "exit", "call": "call", "jump": "loop"}


class Builder:
    def __init__(self, fn, functions, ops, input_sites, control_sites):
        self.fn = fn
        self.functions = functions
        self.ops = ops
        self.graph = {"returns": fn.result, "nodes": {}}
        if fn.params:
            self.graph["params"] = fn.params
        self.nodes = self.graph["nodes"]
        self.pending = [(self.graph, "entry")]
        self.locations = {fn.name.text: fn.name}
        self.input_sites = input_sites
        self.control_sites = control_sites
        self.statement_start = None
        self.loop_exits = []

    def add(self, expr, args=None, name=None, extra=None):
        op = expr.op
        if name is None:
            base = "@" + AUTO[op]
            name = base
            index = 1
            while name in self.fn.reserved or name in self.nodes:
                index += 1
                name = base + str(index)
        if name in self.nodes:
            expr.at.fail(f"duplicate node {name} in {self.fn.name.text}")
        node = {"op": op}
        if args:
            node["inputs"] = args
            if self.input_sites is not None:
                for port, operand in zip(args, expr.args):
                    self.input_sites[(self.fn.name.text, name, port)] = operand
        if extra:
            node.update(extra)
        self.nodes[name] = node
        self.locations[self.fn.name.text + "/" + name] = expr.at
        return name

    def activate(self, name, ports):
        if self.control_sites is not None:
            self.control_sites[(self.fn.name.text, name)] = self.statement_start
        connect(self.pending, name)
        edges = {}
        if ports:
            self.nodes[name]["control"] = {"out": edges}
        self.pending = [(edges, p) for p in ports]

    def value(self, expr, env, name=None):
        op, at = expr.op, expr.at
        if op in ("key", "text"):
            value = at.text
            try:
                if at.kind == "string":
                    value = json.loads(at.text)
            except ValueError:
                at.fail("invalid string escape or control character")
            src, typ = {op: value}, "Key" if op == "key" else "Text"
        elif op in ("param", "ref"):
            if at.text not in env:
                at.fail(f"unknown name {at.text} in {self.fn.name.text}")
            src, typ = env[at.text]
        else:
            extra = None
            if op == "call":
                target = self.functions.get(at.text)
                if target is None:
                    at.fail(f"unknown function {at.text}")
                formal, typ, ports = target.params, target.result, ()
                extra = {"callee": at.text}
            else:
                formal, typ, ports = self.ops[op]
            if len(formal) != len(expr.args):
                at.fail(f"{at.text}: expected {len(formal)} arguments, got {len(expr.args)}")
            args = {k: self.value(arg, env)[0] for k, arg in zip(formal, expr.args)}
            node = self.add(expr, args, name, extra)
            if ports:
                self.activate(node, ports)
            return {"from": node + ".value"}, typ or "Unit"

        if name is not None:
            self.add(Expr("value", at, (expr,)), {"value": src}, name, {"type": typ})
            src = {"from": name + ".value"}
        return src, typ

    def block(self, statements, env):
        for stmt in statements:
            self.statement_start = stmt.at
            if not self.pending:
                stmt.at.fail("unreachable statement")
            if stmt.kind == "loop":
                header = {}
                self.pending.append((header, "first"))
                self.loop_exits.append([])
                self.block(stmt.body, env.copy())
                if "first" not in header:
                    self.statement_start = stmt.at
                    node = self.add(Expr("jump", stmt.at))
                    self.activate(node, ("next",))
                connect(self.pending, header["first"])
                self.pending = self.loop_exits.pop()
            elif stmt.kind == "break":
                if not self.loop_exits:
                    stmt.at.fail("break outside loop")
                jump = self.add(Expr("jump", stmt.at))
                self.activate(jump, ("next",))
                self.loop_exits[-1].extend(self.pending)
                self.pending = []
            elif stmt.kind == "if":
                cond, _ = self.value(stmt.expr, env)
                node = self.add(Expr("if", stmt.at, (stmt.expr,)), {"condition": cond})
                self.activate(node, ("then", "else"))
                yes, no = self.pending
                self.pending = [yes]
                self.block(stmt.body, env.copy())
                yes_exits = self.pending
                self.pending = [no]
                self.block(stmt.otherwise, env.copy())
                self.pending = yes_exits + self.pending
            elif stmt.kind == "return":
                args = {"value": self.value(stmt.expr, env)[0]} if stmt.expr else {}
                node = self.add(Expr("return", stmt.at, (stmt.expr,)), args)
                self.activate(node, ())
            elif stmt.kind == "bind":
                name = stmt.at.text
                result = self.value(stmt.expr, env, name)
                if result[1] == "Unit":
                    stmt.at.fail(f"{name}: cannot bind Unit")
                env[name] = result
            elif stmt.kind == "label":
                self.value(stmt.expr, env, stmt.at.text)
            else:
                if stmt.expr.op not in ("call", "keyboard.read", "console.print_line", "audit.print_line"):
                    stmt.at.fail("expected a call or a named definition")
                self.value(stmt.expr, env)

    def build(self):
        env = {k: ({"param": k}, t) for k, t in self.fn.params.items()}
        self.block(self.fn.body, env)
        if self.pending:
            if self.fn.result != "Unit":
                self.fn.name.fail(f"{self.fn.name.text}: missing return value")
            self.statement_start = self.fn.closing_brace
            node = self.add(Expr("return", self.fn.name))
            self.activate(node, ())
        return self.graph


def parse_graph(source, ops, input_sites=None, control_sites=None, generated_nodes=None):
    definitions = Parser(source).program()
    graph = {"functions": {}}
    locations = {}
    for name, fn in definitions.items():
        builder = Builder(fn, definitions, ops, input_sites, control_sites)
        graph["functions"][name] = builder.build()
        if generated_nodes is not None:
            # Auto IDs are allocated outside the set of names reserved by the source.
            generated_nodes.update((name, nid) for nid in builder.nodes if nid not in fn.reserved)
        locations.update(builder.locations)
    return graph, locations


def error_location(message, locations):
    match = re.match(r"(@\w+)(/@\w+)?", message, re.ASCII)
    if match:
        return locations.get(match.group()) or locations.get(match.group(1))
    return None
