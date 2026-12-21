"""Prespecified local pipelines for the word build study."""

import ctypes as C
from hashlib import sha256

import llvm_native
from versus_c.llvm01 import levels

JUMP = "jump-threading,correlated-propagation,simplifycfg,instcombine,simplifycfg"
THREAD = f"default<O1>,function({JUMP})"
PREFIX = "inferattrs,function(sroa,early-cse,simplifycfg,instcombine,simplifycfg,loop(loop-rotate,indvars),instcombine,simplifycfg,"
SUFFIX = "loop-unroll<O2>,instcombine,simplifycfg),globaldce"
LEAN = PREFIX + SUFFIX
ROUTE = PREFIX + JUMP + "," + SUFFIX

CANDIDATES = ("thread", "lean", "route")
BASES = ("llvm", "word", "o1")


class Short(levels.Profiles):
    settings = {m: levels.SETTINGS[m] for m in BASES}
    settings.update(
        {
            m: (2, v.encode(), False)
            for m, v in zip(CANDIDATES, (THREAD, LEAN, ROUTE), strict=True)
        }
    )
    MODES = BASES + CANDIDATES


class Checked(Short):
    """Check transformed IR only on separate, untimed object builds."""

    def adapt(self, lib):
        lib = super().adapt(lib)
        run = lib.LLVMRunPasses
        verify = lib.LLVMVerifyModule
        text = lib.LLVMPrintModuleToString
        text.argtypes = [C.c_void_p]
        text.restype = C.c_void_p

        def verified(module, *args):
            result = run(module, *args)
            if not result:
                message = C.c_void_p()
                err = verify(module, 2, C.byref(message))
                llvm_native.check_status(lib, err, message)
                ptr = text(module)
                try:
                    self.ir = C.string_at(ptr)
                finally:
                    lib.LLVMDisposeMessage(ptr)
                self.optimized = sha256(self.ir).hexdigest()
            return result

        lib.LLVMRunPasses = verified
        return lib
