"""A single bounded root array in main, Linux x86-64 LP64."""

from ir01 import checked_graphs
from llvm_backend01.borrow import ARRAY, LAYOUT, REF
from llvm_backend01.scalar import Unsupported, module, supported
from llvm_backend01.write import Writer, MUT, validate

STACK_BYTES = 8 * 1024 * 1024
DEFAULT_CAPACITY = STACK_BYTES // 8
STACK = "{ ptr, i64, i64, i64 }"


def root(ir, array=ARRAY):
    if not ir.regions[0]:
        raise Unsupported(f"expected a root {array} in main")
    var = ir.ops[ir.regions[0][0]]
    if var.op != "var" or var.type != array or ir.inputs(var)[0].op != "init":
        raise Unsupported(f"main must start with one var initialized by {array}()")
    return var


def validate_main(ir):
    var = root(ir)
    init = ir.inputs(var)[0]

    def local(v):
        return v.op == "id" and v.type == ARRAY and v.root == var.id

    def allowed(ir, v):
        if v.id in (var.id, init.id) or local(v):
            return True
        args = ir.inputs(v)
        if v.op == "unary" and (v.tag, v.type) in (("&mut ", MUT), ("&", REF)):
            return local(args[0])
        if v.op == "index" or (v.op == "field" and v.tag == "len"):
            return v.type == "usize" and local(args[0])
        if v.op == "assign":
            rhs, place = args
            return (
                place.op == "index"
                and rhs.type == "usize"
                and local(ir.inputs(place)[0])
            )
        if v.op == "method" and v.tag in ("push", "remove", "truncate"):
            return (
                len(args) == 2
                and local(args[0])
                and args[1].type == "usize"
                and v.type == "void"
            )
        return False

    supported(ir, extra=allowed)


class Mutator(Writer):
    width = 8

    def pointer(self, layout, base, *path):
        offsets = ", ".join(f"i32 {n}" for n in path)
        return self.temp(f"getelementptr {layout}, ptr {base}, i32 0, {offsets}")

    def store(self, ty, x, p):
        self.emit(f"store {ty} {x}, ptr {p}")

    def insert(self, data, n, x):
        dest = self.temp(f"getelementptr {self.cell}, ptr {data}, i64 {n}")
        self.store(self.cell, x, dest)

    def move_tail(self, data, length, x):
        count = self.temp(f"sub nuw i64 {length}, {x}")
        size = self.temp(f"mul nuw i64 {count}, {self.width}")
        self.intrinsics.add("declare ptr @memmove(ptr, ptr, i64)")
        dest = self.temp(f"getelementptr {self.cell}, ptr {data}, i64 {x}")
        source = self.temp(f"getelementptr {self.cell}, ptr {dest}, i64 1")
        self.emit(f"call ptr @memmove(ptr {dest}, ptr {source}, i64 {size})")

    def expr(self, v):
        if v.op == "method":
            return self.resize(v)
        return super().expr(v)


class FrameWriter(Mutator):
    array = ARRAY

    def __init__(self, *args, capacity, choice):
        super().__init__(*args, choice=choice)
        self.capacity = capacity
        self.size = capacity * self.width

    def resize_target(self, receiver):
        # Only reachable for a direct, exclusive reborrow of the root.
        array = self.expr(receiver)
        frame = self.pointer(LAYOUT, array, 0, 0)
        stack = self.temp(f"load ptr, ptr {frame}")
        length = self.pointer(LAYOUT, array, 1)
        top = self.pointer(STACK, stack, 1)
        return length, top, self.member(array, 2, "ptr")

    def resize(self, v):
        receiver, operand = self.ir.inputs(v)
        # The receiver is a direct id. The argument can read the
        # previous length, access an element or call a checked function.
        x = self.expr(operand)
        length_ptr, top, data = self.resize_target(receiver)
        n = self.temp(f"load i64, ptr {length_ptr}")
        if v.tag == "push":
            full = self.temp(f"icmp uge i64 {n}, {self.capacity}")
            self.trap_if(full, v.site, "stack capacity")
            length = self.temp(f"add nuw i64 {n}, 1")
            self.insert(data, n, x)
        elif v.tag == "truncate":
            self.trap_if(self.temp(f"icmp ugt i64 {x}, {n}"), v.site, "truncate")
            length = x
        else:
            self.trap_if(self.temp(f"icmp uge i64 {x}, {n}"), v.site, "remove")
            length = self.temp(f"sub nuw i64 {n}, 1")
            self.move_tail(data, length, x)
        self.store("i64", length, length_ptr)
        self.store("i64", length, top)


class Root(FrameWriter):
    def resize_target(self, receiver):
        return self.length, self.top, self.data

    def reserve(self):
        # The only frame starts at 0 and cannot be covered or moved.
        site = root(self.ir, self.array).site
        self.intrinsics.update(
            (
                "declare ptr @mmap(ptr, i64, i32, i32, i32, i64)",
                "declare i32 @munmap(ptr, i64)",
            )
        )
        self.data = self.temp(
            f"call ptr @mmap(ptr null, i64 {self.size}, i32 3, i32 34, i32 -1, i64 0)"
        )
        failed = self.temp(f"icmp eq ptr {self.data}, inttoptr (i64 -1 to ptr)")
        self.trap_if(failed, site, "stack reservation failed")
        self.trap_if(self.temp(f"icmp eq ptr {self.data}, null"), site, "no data stack")
        stack = self.temp(f"alloca {STACK}")
        array = self.temp(f"alloca {LAYOUT}")
        self.top = self.pointer(STACK, stack, 1)
        self.depth = self.pointer(STACK, stack, 2)
        self.frame = self.pointer(LAYOUT, array, 0, 0)
        self.length = self.pointer(LAYOUT, array, 1)
        self.store("ptr", self.data, self.pointer(STACK, stack, 0))
        self.store("i64", 0, self.top)
        self.store("i64", 1, self.depth)
        self.store("i64", self.capacity, self.pointer(STACK, stack, 3))
        self.store("ptr", stack, self.frame)
        self.store("i64", 0, self.pointer(LAYOUT, array, 0, 1))
        self.store("i64", 1, self.pointer(LAYOUT, array, 0, 2))
        self.store("i64", 0, self.length)
        self.store("ptr", self.data, self.pointer(LAYOUT, array, 2))
        return array

    def expr(self, v):
        if v.op == "init":
            return self.reserve()
        return super().expr(v)

    def assign(self, v, value):
        if v.op == "var" and v.type == self.array:
            self.store("ptr", value, f"%slot{v.id}")
            return
        super().assign(v, value)

    def finish(self, value):
        self.store("i64", 0, self.top)
        self.store("i64", 0, self.depth)
        self.store("ptr", "null", self.frame)
        self.emit(f"call i32 @munmap(ptr {self.data}, i64 {self.size})")
        super().finish(value)


def validate_capacity(capacity):
    if type(capacity) is not int or not 1 <= capacity < 2**32:
        raise ValueError("stack capacity must be in 1..4294967295 elements")


def lower(text, *, capacity=DEFAULT_CAPACITY, multiple=False):
    validate_capacity(capacity)
    graphs = checked_graphs(text, library=False)
    return emit(graphs, capacity=capacity, multiple=multiple)


def emit(graphs, *, capacity=DEFAULT_CAPACITY, multiple=False, resize=False):
    validate_capacity(capacity)
    main = graphs["main"]
    choice = "multiple" if multiple else "llvm"

    def check(ir):
        return validate_main(ir) if ir is main else validate(ir, resize=resize)

    def emitter(ir, *args):
        if ir is main:
            return Root(ir, *args, capacity=capacity, choice=choice)
        if resize:
            return FrameWriter(ir, *args, capacity=capacity, choice=choice)
        return Writer(ir, *args, choice=choice)

    return module(graphs, False, emitter=emitter, validate=check)
