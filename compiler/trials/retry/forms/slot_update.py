"""Private ABI for one last-use flat record. Recheck the whole source before attempting it."""
from compiler01 import Compiler, Function, Value, ctype, Error

SCALAR = {"i32", "bool", "usize"}


class Skip(Exception):
    pass


def require(cond):
    if not cond:
        raise Skip


class Slot(Function):
    def __init__(self, compiler, name):
        _, params, ret, self.body = compiler.fns[name]
        require(params and not compiler.info[name]["unknown_effects"])
        self.current, self.record = next(iter(params.items()))
        schema = compiler.records.get(self.record)
        require(self.record not in compiler.entities and schema and all(t in SCALAR for t in schema.values()))
        require(all(t in SCALAR for t in list(params.values())[1:]))
        self.update = ret == self.record
        require(self.update or ret in SCALAR)
        super().__init__(compiler, name, params, ret)
        self.live = set()  # No references, owners, entities, loops or strings in this subset.
        self.env[self.current] = self.binding(self.current)
        self.saves = 0

    def binding(self, name):
        return Value(self.record, "(*slot)", frozenset([name]), name, self.update)

    def is_active(self, x):
        return x.op == "id" and x.args[0] == self.current

    def signature(self, x, mutating):
        require(x.op == "call")
        head, args = x.args
        require(head.op == "id" and args)
        name = head.args[0]
        require(self.comp.slots.get(name) == (self.record, mutating))
        _, params, result, _ = self.comp.fns[name]
        return name, args[0], args[1:], list(params.values())[1:], result

    def scalar_args(self, others, types):
        return [self.value(arg,t).c for arg,t in zip(others,types,strict=True)]

    def eval(self, x, want=None):
        # Use the normal compiler's temporaries, short circuit and checked arithmetic.
        if x.op == "field":
            require(self.is_active(x.args[0]))
        elif x.op == "id":
            require(x.args[0] in self.env and self.env[x.args[0]].t in SCALAR)
        elif x.op == "call":
            name, source, others, types, result = self.signature(x, False)
            require(self.is_active(source))
            args = ["slot", *self.scalar_args(others,types)]
            return self.temp(result, "slot_" + name + "(" + ",".join(args) + ")")
        elif x.op == "unary":
            require(x.args[0] in ("!", "-"))
        else:
            require(x.op in ("binary", "literal"))
        return super().eval(x, want)

    def transfer(self, x, pointer="slot"):
        if self.is_active(x):
            return
        name, source, others, types, result = self.signature(x, True)
        # Later scalar arguments can still observe the original record or trap.
        # Evaluate an earlier mutating transformation on its own copy in that case.
        if not self.is_active(source) and others:
            self.saves += 1
            saved = f"copy{self.saves}"
            self.emit(f"{ctype(self.record)} {saved}=*{pointer};")
            self.transfer(source, "&"+saved)
            rest = self.scalar_args(others,types)
            self.emit(f"*{pointer}={saved};")
        else:
            self.transfer(source, pointer)
            rest = self.scalar_args(others,types)
        self.emit(f"slot_{name}(" + ",".join([pointer,*rest]) + ");")

    def lower(self, body):
        # Branches can transfer the active name only if this branch exits.
        initial = self.current
        saved = self.env.copy()
        exits = False
        for line in body:
            require(not exits)
            args = line.args
            if line.op == "return":
                if self.update:
                    self.transfer(args[0])
                    self.emit("return;")
                else:
                    value = self.value(args[0],self.result)
                    self.emit("return "+value.c+";")
                exits = True
            elif line.op == "if":
                cond = self.value(args[0],"bool")
                self.emit("if (" + cond.c + ") {")
                yes = self.lower(args[1])
                self.emit("} else {")
                no = self.lower(args[2])
                self.emit("}")
                exits = yes and no
            elif line.op in ("var","let"):
                name, t, rhs = args
                if self.is_active(rhs):
                    require(self.update)
                    del self.env[self.current]
                    self.current = name
                    self.env[name] = self.binding(name)
                else:
                    require(t is None or t in SCALAR)
                    value = self.value(rhs,t)
                    require(value.t in SCALAR)
                    self.emit(f"{ctype(value.t)} v_{name}={value.c};")
                    self.env[name] = Value(value.t,"v_"+name)
            elif line.op == "assign" and self.update:
                lhs, rhs = args
                if self.is_active(lhs):
                    self.transfer(rhs)
                else:
                    require(lhs.op == "field" and self.is_active(lhs.args[0]))
                    typ = self.comp.records[self.record][lhs.args[1]]
                    value = self.value(rhs,typ)
                    self.emit("slot->f_"+lhs.args[1]+"="+value.c+";")
            else:
                raise Skip
        require(exits or initial == self.current)
        self.current, self.env = initial, saved
        return exits

    def code(self):
        require(self.lower(self.body))
        params = list(self.params.items())
        name = self.function_name
        t = ctype(self.record)
        ret = ctype(self.result)
        rest = "".join(", " + ctype(k) + " v_" + n for n,k in params[1:])
        arg = "v_" + params[0][0]
        signature = ("void" if self.update else ret) + " slot_" + name
        pointer = ("" if self.update else "const ") + t + " *slot"
        inner = f"static {signature}({pointer}{rest}) {{\n" + "\n".join(self.lines) + "\n}\n"
        actuals = "&"+arg+"".join(",v_"+n for n,k in params[1:])
        call = f"slot_{name}({actuals});"
        body = call+"\nreturn "+arg+";" if self.update else "return "+call
        return inner + f"{ret} fn_{name}({t} {arg}{rest}) {{\n{body}\n}}\n"


class SlotCompiler(Compiler):
    def check_module(self, library):
        super().check_module(library)
        if self.static_lanes:
            self.slots = {}
            return
        self.slots, self.snapshots = {}, {}
        serial = self.serial
        for name in self.done:
            try:
                f = Slot(self,name)
                code = f.code()
            except (Skip, Error, RecursionError):
                continue
            self.done[name] = code
            self.slots[name] = f.record, f.update
            self.snapshots[name] = f.saves
        self.serial = serial
