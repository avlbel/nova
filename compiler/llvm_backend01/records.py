"""A flat record as the element of a single root array. Linux x86-64 LP64."""

from llvm_backend01 import owner, scalar

MEMORY = {"i32": ("i32", 4), "bool": ("i8", 1), "usize": ("i64", 8)}


def aligned(offset, alignment):
    return (offset + alignment - 1) // alignment * alignment


class Shape:
    """Declaration order and the matching natural C/LLVM struct layout."""

    def __init__(self, compiler, name):
        fields = compiler.records.get(name)
        if (
            not fields
            or name in compiler.entities
            or any(t not in MEMORY for t in fields.values())
        ):
            raise scalar.Unsupported(f"expected a flat nonempty struct, got {name}")
        self.name = name
        self.array = f"Array<{name}>"
        self.ref = "&" + self.array
        self.mut = "&mut " + self.array
        self.fields = fields
        self.index = {key: i for i, key in enumerate(fields)}
        self.cell = "{ " + ", ".join(MEMORY[t][0] for t in fields.values()) + " }"
        self.alignment = 1
        self.offset = {}
        end = 0
        for key, t in fields.items():
            size = MEMORY[t][1]
            self.alignment = max(self.alignment, size)
            self.offset[key] = aligned(end, size)
            end = self.offset[key] + size
        self.width = aligned(end, self.alignment)

    def validate(self, ir, main):
        refs = (self.ref, self.mut)
        if sum(v.op == "param" and v.type in refs for v in ir.ops) > 1:
            raise scalar.Unsupported("only one array parameter per function")
        var = owner.root(ir, self.array) if main else None

        def direct(v, write=False):
            if v.op != "id" or v.type not in (self.array, *refs):
                return False
            if var:
                return v.root == var.id
            p = ir.ops[v.root]
            return p.op == "param" and (
                p.type == self.mut or (not write and p.type == self.ref)
            )

        def allowed(ir, v):
            if var and (v is var or v is ir.inputs(var)[0]):
                return True
            if (v.op == "param" and v.type in refs) or direct(v):
                return True
            args = ir.inputs(v)
            if v.op == "unary" and (v.tag, v.type) in (
                ("&mut ", self.mut),
                ("&", self.ref),
            ):
                return direct(args[0], v.type == self.mut)
            if v.op == "index":
                return v.type == self.name and direct(args[0])
            if v.op == "field":
                if args[0].type == self.name:
                    return self.fields.get(v.tag) == v.type
                return v.tag == "len" and v.type == "usize" and direct(args[0])
            if v.op == "method" and v.tag in ("push", "truncate", "remove"):
                expected = self.name if v.tag == "push" else "usize"
                return (
                    direct(args[0], True)
                    and args[1].type == expected
                    and v.type == "void"
                )
            if v.op == "assign":
                rhs, dest = args
                if dest.op == "field":
                    (dest,) = ir.inputs(dest)
                elif rhs.type != self.name:
                    return False
                if dest.op == "index":
                    return direct(ir.inputs(dest)[0], True)
                return dest.op == "id" and dest.type == self.name
            return v.type == self.name and v.op in ("record", "var", "let", "id")

        scalar.supported(ir, extra=allowed)


class Access:
    def __init__(self, *args, shape, **kwargs):
        self.shape = shape
        self.array = shape.array
        self.width = shape.width
        self.cell = shape.cell
        self.types = {
            **scalar.TYPES,
            shape.name: shape.cell,
            shape.array: "ptr",
            shape.ref: "ptr",
            shape.mut: "ptr",
        }
        super().__init__(*args, **kwargs)

    def memory(self, ty, x):
        if ty == "bool":
            x = self.temp(f"zext i1 {x} to i8")
        return MEMORY[ty][0], x

    def expr(self, v):
        s = self.shape
        if v.op == "unary" and v.type in (s.ref, s.mut):
            return self.expr(self.ir.inputs(v)[0])
        if v.op == "record":
            result = "poison"
            # Evaluation follows source order. The position follows declaration order.
            for field, value in zip(v.fields, self.ir.inputs(v), strict=True):
                ty, x = self.memory(value.type, self.expr(value))
                result = self.temp(
                    f"insertvalue {s.cell} {result}, {ty} {x}, {s.index[field]}"
                )
            return result
        if v.op == "field":
            (base,) = self.ir.inputs(v)
            if base.type == s.name:
                x = self.temp(
                    f"extractvalue {s.cell} {self.expr(base)}, {s.index[v.tag]}"
                )
                return self.temp(f"trunc i8 {x} to i1") if v.type == "bool" else x
        return super().expr(v)

    def assign(self, v, value):
        if v.op == "assign":
            place = self.ir.inputs(v)[1]
            if place.op == "field":
                (base,) = self.ir.inputs(place)
                ptr = self.address(base) if base.op == "index" else f"%slot{base.root}"
                field = self.pointer(self.cell, ptr, self.shape.index[place.tag])
                ty, x = self.memory(place.type, value)
                self.store(ty, x, field)
                return
        super().assign(v, value)


class Root(Access, owner.Root):
    pass


class Helper(Access, owner.FrameWriter):
    pass


def emit(graphs, *, capacity=None):
    main = graphs["main"]
    var = main.ops[main.regions[0][0]]
    if not var.type.startswith("Array<"):
        raise scalar.Unsupported("main must start with an array")
    shape = Shape(main.f.comp, var.type[6:-1])
    limit = owner.STACK_BYTES // shape.width if capacity is None else capacity
    owner.validate_capacity(limit)
    if limit * shape.width >= 2**64:
        raise scalar.Unsupported("record array exceeds address space")

    def emitter(ir, *args):
        cls = Root if ir is main else Helper
        return cls(ir, *args, shape=shape, capacity=limit, choice="llvm")

    return scalar.module(
        graphs,
        False,
        emitter=emitter,
        validate=lambda ir: shape.validate(ir, ir is main),
    )
