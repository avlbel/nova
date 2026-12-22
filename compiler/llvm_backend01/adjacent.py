"""An isolated, single-export lowering for adjacent signed record fields.

Only consume checked, typed library graphs, on Linux x86-64. No dependence
on source names, the test harness, global LLVM settings or cross-run state.
"""

from dataclasses import dataclass
from functools import partial

from compiler01 import deref, inner
from llvm_backend01 import external, records, scalar
from llvm_backend01.loops import binary, initial, literal, read

PASSES = (
    b"inferattrs,function(sroa,early-cse,simplifycfg,instcombine,simplifycfg,"
    b"loop(loop-rotate,indvars),instcombine,simplifycfg,jump-threading,"
    b"correlated-propagation,simplifycfg,instcombine,simplifycfg,"
    b"loop-unroll<O2>,instcombine,simplifycfg),globaldce"
)
METADATA = (
    '!0 = distinct !{!0, !{!"llvm.loop.unroll.count", i32 4}, '
    '!{!"llvm.loop.align", i32 64}}\n'
)


@dataclass(frozen=True)
class Proof:
    array: int
    test: int
    condition: int
    indices: frozenset
    additions: frozenset


def prove(ir, param):
    """Recognize only a closed sequence of statements and pure expressions."""

    def rows(region):
        return [ir.ops[i] for i in ir.regions[region]]

    def direct(node):
        return node.op == "id" and node.root == param.id

    def length(node):
        return node.op == "field" and node.tag == "len" and direct(ir.inputs(node)[0])

    def index(node):
        return node.op == "index" and direct(ir.inputs(node)[0])

    def plus_one(node, root):
        if not binary(node, "+"):
            return False
        x, y = ir.inputs(node)
        return read(x, root) and literal(y) == 1

    def increment(node, root):
        if node.op != "assign":
            return False
        rhs, lhs = ir.inputs(node)
        return read(lhs, root) and plus_one(rhs, root)

    outer = rows(0)
    if len(outer) != 5 or ir.result != "usize":
        return None
    a, b, loop, resize, result = outer
    if (loop.op, resize.op, result.op) != ("while", "do", "return"):
        return None
    if any(initial(ir, x.id, loop) != 0 for x in (a, b)):
        return None
    (test,) = ir.inputs(loop)
    if not binary(test, "<"):
        return None
    cursor, n = ir.inputs(test)
    if cursor.op != "id" or cursor.root not in (a.id, b.id) or not length(n):
        return None
    src = cursor.root
    dst = b.id if src == a.id else a.id
    (method,) = ir.inputs(resize)
    if method.op != "method" or method.tag != "truncate":
        return None
    array, end = ir.inputs(method)
    if not direct(array) or not read(end, dst) or not read(ir.inputs(result)[0], dst):
        return None

    body = rows(loop.regions[0])
    if len(body) != 3:
        return None
    item, branch, advance = body
    if (item.op, branch.op) != ("let", "if") or not increment(advance, src):
        return None
    (current,) = ir.inputs(item)
    if not index(current) or not read(ir.inputs(current)[1], src):
        return None
    keep = rows(branch.regions[0])
    if len(keep) != 2 or any(rows(k) for k in branch.regions[1:]):
        return None
    store, step = keep
    if store.op != "assign" or not increment(step, dst):
        return None
    value, target = ir.inputs(store)
    if value.op != "id" or value.root != item.id or not index(target):
        return None
    if not read(ir.inputs(target)[1], dst):
        return None

    (condition,) = ir.inputs(branch)
    if not binary(condition, "&&"):
        return None
    limit, compare = ir.inputs(condition)
    if not binary(limit, "<") or not any(
        binary(compare, op) for op in ("!=", "<", ">")
    ):
        return None
    successor, size = ir.inputs(limit)
    if not plus_one(successor, src) or not length(size):
        return None
    left, right = ir.inputs(compare)
    if left.op != "field" or right.op != "field":
        return None
    (base,) = ir.inputs(left)
    (other,) = ir.inputs(right)
    if base.op != "id" or base.root != item.id or not index(other):
        return None
    at = ir.inputs(other)[1]
    if not plus_one(at, src):
        return None

    # At loop entry 0 <= dst <= src. The store precedes the only possible
    # increment of dst. Only src+1 < len can reach the comparison. The last
    # iteration reads a valid record but cannot store, trap or expose src.
    return Proof(
        param.id,
        test.id,
        condition.id,
        frozenset((current.id, other.id, target.id)),
        frozenset((at.id, ir.inputs(step)[0].id)),
    )


class Adjacent(external.RecordExternal):
    def __init__(self, *args, proof, **kwargs):
        super().__init__(*args, **kwargs)
        self.proof = proof
        self.cell = self.types[self.shape.name] = "i64"
        self.fields = {}

    def loop(self, v):
        ref = f"%arg{self.proof.array}"
        self.fields = {
            1: super().member(ref, 1, "i64"),
            2: super().member(ref, 2, "ptr"),
        }
        super().loop(v)
        self.fields = {}

    def member(self, ref, number, ty):
        if number in self.fields:
            return self.fields[number]
        return super().member(ref, number, ty)

    def jump(self, label):
        # The single latch is the only backward jump in this graph.
        if self.current is not None and label + ":" in self.lines:
            self.end(f"br label %{label}, !llvm.loop !0")
        else:
            super().jump(label)

    def guard_index(self, v, index, at, ref):
        if v.id not in self.proof.indices:
            super().guard_index(v, index, at, ref)

    def binary(self, v):
        x, y = self.ir.inputs(v)
        if v.id == self.proof.test:
            i, n = self.expr(x), self.expr(y)
            positive = self.temp(f"icmp ne i64 {n}, 0")
            delta = self.temp(f"zext i1 {positive} to i64")
            pairs = self.temp(f"sub nuw i64 {n}, {delta}")
            return self.temp(f"icmp ult i64 {i}, {pairs}")
        if v.id == self.proof.condition:
            return self.expr(y)
        if v.id in self.proof.additions:
            return self.temp(f"add nuw i64 {self.expr(x)}, {self.expr(y)}")
        return super().binary(v)

    def expr(self, v):
        if v.op == "index":
            return self.temp(f"load i64, ptr {self.address(v)}, align 4")
        if v.op == "field":
            (base,) = self.ir.inputs(v)
            if base.type == self.shape.name:
                offset = self.shape.offset[v.tag]
                if base.op == "index":
                    ptr = self.address(base)
                    loc = self.temp(f"getelementptr i8, ptr {ptr}, i64 {offset}")
                    return self.temp(f"load i32, ptr {loc}, align 4")
                word = self.expr(base)
                if offset:
                    word = self.temp(f"lshr i64 {word}, {8 * offset}")
                return self.temp(f"trunc i64 {word} to i32")
        return super().expr(v)

    def assign(self, v, value):
        if v.op == "assign":
            dest = self.ir.inputs(v)[1]
            if dest.op == "index":
                self.emit(f"store i64 {value}, ptr {self.address(dest)}, align 4")
                return
        return super().assign(v, value)


def candidate(graphs):
    if len(graphs) != 1:
        return None
    (ir,) = graphs.values()
    params = [v for v in ir.ops if v.op == "param"]
    if len(params) != 1 or not params[0].type.startswith("&mut Array<"):
        return None
    name = inner(deref(params[0].type))
    fields = ir.f.comp.records.get(name, {})
    if tuple(fields.values()) != ("i32", "i32") or name in ir.f.comp.entities:
        return None
    shape = records.Shape(ir.f.comp, name)
    proof = prove(ir, params[0])
    if not proof:
        return None
    emitter = partial(Adjacent, choice="llvm", shape=shape, proof=proof)
    validate = partial(shape.validate, main=False)
    return scalar.module(graphs, True, emitter=emitter, validate=validate) + METADATA


def supported(lib):
    """Version the pipeline by the loaded C API, never by a filename."""
    import ctypes as C

    version = getattr(lib, "LLVMGetVersion", None)
    if version is None:
        return False
    version.argtypes = [C.POINTER(C.c_uint)] * 3
    version.restype = None
    parts = [C.c_uint() for _ in range(3)]
    version(*map(C.byref, parts))
    return parts[0].value == 19
