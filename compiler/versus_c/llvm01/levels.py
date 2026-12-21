"""Scoped, serial-only controls for the LLVM word experiment."""

from contextlib import contextmanager
import ctypes as C

import llvm_native
from versus_c.llvm01 import record_word

DEFAULT = b"default<O2>"
SETTINGS = {
    "llvm": (2, DEFAULT, False),
    "word": (2, DEFAULT, False),
    "less": (1, DEFAULT, False),
    "o1": (2, b"default<O1>", False),
    "hint": (2, b"default<O1>", True),
    "tail": (
        2,
        b"default<O1>,function(loop-unroll<O2>,instcombine,simplifycfg)",
        False,
    ),
}


class Profiles:
    settings = SETTINGS
    MODES = tuple(SETTINGS)
    mode = None

    def lower(self, text, mode):
        if mode not in self.settings:
            raise ValueError(mode)
        self.mode = mode
        return record_word.lower(text, "llvm" if mode == "llvm" else "word")

    def adapt(self, lib):
        level, pipeline, unroll = self.settings[self.mode]
        machine = lib.LLVMCreateTargetMachine
        passes = lib.LLVMRunPasses

        def create(target, triple, cpu, features, opt, reloc, model):
            assert opt == 2
            return machine(target, triple, cpu, features, level, reloc, model)

        def run(module, options, tm, builder):
            assert options == DEFAULT
            if unroll:
                flag = lib.LLVMPassBuilderOptionsSetLoopUnrolling
                flag.restype = None
                flag.argtypes = [C.c_void_p, C.c_int]
                flag(builder, 1)
            return passes(module, pipeline, tm, builder)

        lib.LLVMCreateTargetMachine = create
        lib.LLVMRunPasses = run
        return lib


@contextmanager
def profiles(profile=Profiles):
    p = profile()
    original = llvm_native.native_api

    def select(**kwargs):
        return p.adapt(original(**kwargs))

    llvm_native.native_api = select
    try:
        yield p
    finally:
        llvm_native.native_api = original
