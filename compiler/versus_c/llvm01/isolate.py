"""Function-local neighbor metadata vs a restricted one-function pipeline.

Experimental collector. Only levels.profiles owns the (serial) LLVM shims.
"""

import ctypes as C

import llvm_native
from functools import partial
from compiler01 import deref, inner
from ir01 import checked_graphs
from llvm_backend01 import driver, external, records, scalar, write
from versus_c.llvm01 import loop_hint, neighbor, short_passes, unroll

CANDIDATES = ("local", "solo")


def major():
    lib = llvm_native.load_library(
        names=("libLLVM.so.19.1", "libLLVM-19.so", "libLLVM-17.so")
    )
    get = lib.LLVMGetVersion
    get.argtypes = [C.POINTER(C.c_uint)] * 3
    get.restype = None
    parts = [C.c_uint() for _ in range(3)]
    get(*map(C.byref, parts))
    return parts[0].value


def lower(text, version, mode):
    if mode not in CANDIDATES:
        raise ValueError(mode)
    graphs = checked_graphs(text, library=True)
    driver.target()
    if version != 19 or (mode == "solo" and len(graphs) != 1):
        return external.emit(graphs), ()
    arrays = {
        deref(v.type)
        for ir in graphs.values()
        for v in ir.ops
        if v.op == "param" and deref(v.type).startswith("Array<")
    }
    if len(arrays) != 1 or write.ARRAY in arrays:
        return external.emit(graphs), ()
    shape = records.Shape(next(iter(graphs.values())).f.comp, inner(next(iter(arrays))))
    called = {v.tag for g in graphs.values() for v in g.ops if v.op == "call"}
    names = {id(ir): name for name, ir in graphs.items()}
    chosen, metadata = [], []

    class Local(neighbor.CurrentRows):
        def jump(self, label):
            if self.current is not None and label + ":" in self.lines:
                k = len(metadata)
                token = "!{" + unroll.HINT["quad"] + "}"
                metadata.append(f"!{k} = distinct !{{!{k}, {token}{loop_hint.HINT}}}\n")
                self.end(f"br label %{label}, !llvm.loop !{k}")
            else:
                super().jump(label)

    def select(ir, messages, intrinsics):
        name = names[id(ir)]
        args = ir, messages, intrinsics
        if name not in called:
            rows = Local(*args, shape=shape, mode="both", choice="llvm")
            if rows.bound:
                chosen.append(name)
                return rows
        return external.RecordExternal(*args, shape=shape, choice="llvm")

    code = scalar.module(
        graphs, True, emitter=select, validate=partial(shape.validate, main=False)
    )
    assert len(metadata) == len(chosen)
    return code + "".join(metadata), tuple(chosen)


def profile(version=None):
    class Profile(short_passes.Short):
        MODES = ("llvm", *CANDIDATES)
        selected = ()

        def lower(self, text, mode):
            if mode == "llvm":
                self.mode, self.selected = "llvm", ()
                graphs = checked_graphs(text, library=True)
                driver.target()
                return external.emit(graphs)
            code, self.selected = lower(
                text, version if version is not None else major(), mode
            )
            self.mode = "route" if self.selected and mode == "solo" else "llvm"
            return code

    return Profile
