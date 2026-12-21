"""Checked Nova 0.1 scalar IR to LLVM IR. Linux x86-64 LP64 only."""

from ir01 import checked_graphs

TYPES = {"usize": "i64", "i32": "i32", "bool": "i1", "void": "void"}
OPS = frozenset(
    "param literal var let id unary binary call assign do return if while loop break continue".split()
)
MATH = {"+": "add", "-": "sub", "*": "mul"}
COMPARE = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}


class Unsupported(ValueError):
    """The program passed the front end but exceeds this backend."""

    function = None


def supported(ir, *, extra=None):
    if ir.result not in TYPES:
        raise Unsupported(f"unsupported return {ir.result}")
    for v in ir.ops:
        if extra is not None and extra(ir, v):
            continue
        if (
            v.type not in TYPES
            or v.op not in OPS
            or (v.op == "unary" and v.tag not in ("!", "-"))
        ):
            raise Unsupported(f"{v.site}: unsupported {v.op} {v.type}")
        if v.op == "assign" and ir.ops[v.inputs[1]].op != "id":
            raise Unsupported(f"{v.site}: expected a scalar variable")


def result(typ):
    return "zeroext i1" if typ == "bool" else TYPES[typ]


class Function:
    types = TYPES

    def argument(self, typ, value):
        rep = "i1 zeroext" if typ == "bool" else self.types[typ]
        return f"{rep} {value}"

    def __init__(self, ir, messages, intrinsics):
        self.ir = ir
        self.messages = messages
        self.intrinsics = intrinsics
        self.lines = []
        self.number = 0
        self.current = None
        self.loops = []

    def fresh(self):
        self.number += 1
        return f"r{self.number}"

    def start(self, label):
        self.lines.append(label + ":")
        self.current = label

    def emit(self, text):
        assert self.current is not None
        self.lines.append("  " + text)

    def temp(self, text):
        reg = "%" + self.fresh()
        self.emit(f"{reg} = {text}")
        return reg

    def end(self, text):
        self.emit(text)
        self.current = None

    def jump(self, label):
        if self.current is not None:
            self.end(f"br label %{label}")

    def branch(self, cond, yes, no):
        self.end(f"br i1 {cond}, label %{yes}, label %{no}")

    def trap_if(self, test, site, why):
        fail, ok = self.fresh(), self.fresh()
        self.branch(test, fail, ok)
        self.start(fail)
        data = f"{site}: Nova trap: {why}\n".encode("ascii") + b"\0"
        msg = self.messages.setdefault(data, f"@.msg{len(self.messages)}")
        err = self.temp("load ptr, ptr @stderr")
        self.emit(f"call i32 @fputs(ptr {msg}, ptr {err})")
        self.emit("call void @abort()")
        self.end("unreachable")
        self.start(ok)

    def checked(self, op, kind, a, b, site):
        ty = TYPES[kind]
        sign = "s" if kind == "i32" else "u"
        name = f"@llvm.{sign}{MATH[op]}.with.overflow.{ty}"
        pair = f"{{{ty}, i1}}"
        self.intrinsics.add(f"declare {pair} {name}({ty}, {ty})")
        r = self.temp(f"call {pair} {name}({ty} {a}, {ty} {b})")
        bit = self.temp(f"extractvalue {pair} {r}, 1")
        self.trap_if(bit, site, "overflow")
        return self.temp(f"extractvalue {pair} {r}, 0")

    def logical(self, op, left, right):
        a = self.expr(left)
        origin = self.current
        rhs, done = self.fresh(), self.fresh()
        if op == "&&":
            self.branch(a, rhs, done)
        else:
            self.branch(a, done, rhs)
        self.start(rhs)
        b = self.expr(right)
        end = self.current
        self.jump(done)
        self.start(done)
        return self.temp(f"phi i1 [ {a}, %{origin} ], [ {b}, %{end} ]")

    def binary(self, v):
        op = v.tag
        left, right = self.ir.inputs(v)
        if op in ("&&", "||"):
            return self.logical(op, left, right)
        a = self.expr(left)
        b = self.expr(right)
        kind = left.type
        ty = TYPES[kind]
        sign = "s" if kind == "i32" else "u"
        if op in COMPARE:
            cmp = COMPARE[op] if op in ("==", "!=") else sign + COMPARE[op]
            return self.temp(f"icmp {cmp} {ty} {a}, {b}")
        if op in MATH:
            return self.checked(op, kind, a, b, v.site)
        if op not in ("/", "%"):
            raise Unsupported(f"{v.site}: unsupported operator {op}")
        self.trap_if(self.temp(f"icmp eq {ty} {b}, 0"), v.site, "zero divisor")
        if kind == "i32":
            low = self.temp(f"icmp eq i32 {a}, -2147483648")
            neg = self.temp(f"icmp eq i32 {b}, -1")
            self.trap_if(self.temp(f"and i1 {low}, {neg}"), v.site, "overflow")
        instr = "div" if op == "/" else "rem"
        return self.temp(f"{sign}{instr} {ty} {a}, {b}")

    def expr(self, v):
        if v.op == "literal":
            return v.tag if v.type == "bool" else str(int(v.tag))
        if v.op == "id":
            return self.temp(f"load {self.types[v.type]}, ptr %slot{v.root}")
        if v.op == "unary":
            (child,) = self.ir.inputs(v)
            if v.tag == "!":
                return self.temp(f"xor i1 {self.expr(child)}, true")
            if child.op == "literal" and child.tag == "2147483648":
                return "-2147483648"
            return self.checked("-", "i32", "0", self.expr(child), v.site)
        if v.op == "binary":
            return self.binary(v)
        if v.op == "call":
            args = ", ".join(
                self.argument(x.type, self.expr(x)) for x in self.ir.inputs(v)
            )
            call = f"call {result(v.type)} @fn_{v.tag}({args})"
            if v.type == "void":
                self.emit(call)
                return None
            return self.temp(call)
        raise Unsupported(f"{v.site}: unsupported expression {v.op}")

    def loop(self, v):
        args = self.ir.inputs(v)
        test, body, out = self.fresh(), self.fresh(), self.fresh()
        self.jump(test)
        self.start(test)
        if args:
            self.branch(self.expr(args[0]), body, out)
        else:
            self.jump(body)
        self.start(body)
        self.loops.append((test, out))
        self.block(v.regions[0])
        self.loops.pop()
        self.jump(test)
        self.start(out)

    def assign(self, v, value):
        ty = self.types[self.ir.ops[v.root].type]
        self.emit(f"store {ty} {value}, ptr %slot{v.root}")

    def finish(self, value):
        self.end(
            "ret void" if value is None else f"ret {TYPES[self.ir.result]} {value}"
        )

    def block(self, region):
        for key in self.ir.regions[region]:
            if self.current is None:
                break
            v = self.ir.ops[key]
            args = self.ir.inputs(v)
            if v.op in ("let", "var", "assign"):
                # Nova evaluates the RHS before the destination, even on failure.
                self.assign(v, self.expr(args[0]))
            elif v.op == "do":
                self.expr(args[0])
            elif v.op == "return":
                self.finish(self.expr(args[0]) if args else None)
            elif v.op == "if":
                yes, no, done = self.fresh(), self.fresh(), self.fresh()
                self.branch(self.expr(args[0]), yes, no)
                for label, part in zip((yes, no), v.regions, strict=True):
                    self.start(label)
                    self.block(part)
                    self.jump(done)
                self.start(done)
            elif v.op in ("loop", "while"):
                self.loop(v)
            elif v.op in ("break", "continue"):
                test, out = self.loops[-1]
                self.jump(out if v.op == "break" else test)
            else:
                raise Unsupported(f"{v.site}: unsupported statement {v.op}")

    def render(self, key):
        params = [v for v in self.ir.ops if v.op == "param"]
        args = ", ".join(self.argument(p.type, f"%arg{p.id}") for p in params)
        self.lines.append(f"define {result(self.ir.result)} @fn_{key}({args}) {{")
        self.start("entry")
        # No stack growth on loop back edges. LLVM promotes the slots to SSA.
        for v in self.ir.ops:
            if v.op in ("param", "var", "let"):
                self.emit(f"%slot{v.id} = alloca {self.types[v.type]}")
        for p in params:
            self.emit(f"store {self.types[p.type]} %arg{p.id}, ptr %slot{p.id}")
        self.block(0)
        if self.current is not None:
            # The front end has checked all return paths. A join after
            # two returning branches may have no predecessors.
            self.end("ret void" if self.ir.result == "void" else "unreachable")
        self.lines.append("}")
        return "\n".join(self.lines)


def module(graphs, library, *, emitter=Function, validate=supported):
    for name, ir in graphs.items():
        try:
            validate(ir)
        except Unsupported as exc:
            exc.function = name
            raise
    messages, intrinsics = {}, set()
    bodies = [
        emitter(ir, messages, intrinsics).render(key) for key, ir in graphs.items()
    ]
    header = sorted(intrinsics)
    if messages:
        header.extend(
            (
                "@stderr = external global ptr",
                "declare i32 @fputs(ptr, ptr)",
                "declare void @abort() noreturn",
            )
        )
        for data, name in messages.items():
            value = "".join(f"\\{b:02X}" for b in data)
            header.append(
                f'{name} = private unnamed_addr constant [{len(data)} x i8] c"{value}"'
            )
    if not library:
        bodies.append(
            "define i32 @main() {\n  %r = call i32 @fn_main()\n  ret i32 %r\n}"
        )
    return "\n".join(header + bodies) + "\n"


def lower(text, *, library=False):
    graphs = checked_graphs(text, library=library)
    return module(graphs, library)
