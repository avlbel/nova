"""Array parameters of a library. The caller retains the stack and frame."""

from functools import partial

from llvm_backend01 import owner, records, scalar, write
from llvm_backend01.borrow import ARRAY, LAYOUT
from compiler01 import deref, inner


class External(owner.Mutator):
    def load(self, ty, layout, base, *path):
        ptr = self.pointer(layout, base, *path)
        return self.temp(f"load {ty}, ptr {ptr}")

    def resize_frame(self, array, length, site):
        stack = self.load("ptr", LAYOUT, array, 0, 0)
        self.trap_if(
            self.temp(f"icmp eq ptr {stack}, null"), site, "covered stack frame"
        )
        level = self.load("i64", LAYOUT, array, 0, 2)
        depth = self.load("i64", owner.STACK, stack, 2)
        self.trap_if(
            self.temp(f"icmp ne i64 {level}, {depth}"), site, "covered stack frame"
        )
        mark = self.load("i64", LAYOUT, array, 0, 1)
        capacity = self.load("i64", owner.STACK, stack, 3)
        room = self.temp(f"sub i64 {capacity}, {mark}")
        self.trap_if(
            self.temp(f"icmp ugt i64 {length}, {room}"), site, "stack capacity"
        )
        top = self.temp(f"add i64 {mark}, {length}")
        self.store("i64", top, self.pointer(owner.STACK, stack, 1))

    def resize(self, v):
        receiver, operand = self.ir.inputs(v)
        x = self.expr(operand)
        array = self.expr(receiver)
        field = self.pointer(LAYOUT, array, 1)
        n = self.temp(f"load i64, ptr {field}")
        if v.tag == "push":
            # The ABI requires live Nova storage. Its capacity fits in uint32.
            length = self.temp(f"add i64 {n}, 1")
            self.resize_frame(array, length, v.site)
            self.insert(self.member(array, 2, "ptr"), n, x)
            self.store("i64", length, field)
            return
        if v.tag == "truncate":
            self.trap_if(self.temp(f"icmp ugt i64 {x}, {n}"), v.site, "truncate")
            length = x
        else:
            self.trap_if(self.temp(f"icmp uge i64 {x}, {n}"), v.site, "remove")
            length = self.temp(f"sub nuw i64 {n}, 1")
        # In C11 both changes are already observable on a covered-frame trap.
        self.store("i64", length, field)
        if v.tag == "remove":
            self.move_tail(self.member(array, 2, "ptr"), length, x)
        self.resize_frame(array, length, v.site)


class RecordExternal(records.Access, External):
    pass


def fixed_pair(ir):
    refs = tuple(v.type for v in ir.ops if v.op == "param" and v.type in write.REFERENCES)
    return refs in (write.REFERENCES, write.REFERENCES[::-1])


def validate_fixed(ir):
    if fixed_pair(ir):
        scalar.supported(ir, extra=write.exclusive_op)
    else:
        write.validate(ir)


def emit(graphs):
    arrays = {
        deref(v.type)
        for ir in graphs.values()
        for v in ir.ops
        if v.op == "param" and deref(v.type).startswith("Array<")
    }
    if arrays and arrays != {ARRAY}:
        if len(arrays) != 1:
            raise scalar.Unsupported("only one array element type per library")
        shape = records.Shape(
            next(iter(graphs.values())).f.comp, inner(next(iter(arrays)))
        )
        emitter = partial(RecordExternal, choice="llvm", shape=shape)
        validate = partial(shape.validate, main=False)
    elif any(fixed_pair(ir) for ir in graphs.values()):
        # Apply the fixed-size restriction to callees too. Separate descriptors
        # and per-access guards do not require equal lengths or IR noalias.
        emitter = partial(write.Writer, choice="llvm")
        validate = validate_fixed
    else:
        emitter = partial(External, choice="llvm")
        validate = partial(write.validate, resize=True)
    return scalar.module(graphs, True, emitter=emitter, validate=validate)
