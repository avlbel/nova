"""Emit a native PIC object using the LLVM 17/19 C API."""
import ctypes as C
from ctypes.util import find_library
from contextlib import ExitStack
import os


P = C.c_void_p
S = C.c_char_p
I = C.c_int
OUT = C.POINTER(P)


def load_library(*, names=None):
    override = os.environ.get("NOVA_LLVM_LIB")
    if override:
        names = [override]
    elif names is None:
        names = [find_library("LLVM-19"), find_library("LLVM-17")]
    for name in filter(None, names):
        try:
            return C.CDLL(name)
        except OSError:
            if override:
                raise
    raise ValueError("install a shared LLVM 19 or 17 library, or set NOVA_LLVM_LIB to its path")


def native_api(*, names=None):
    lib = load_library(names=names)
    signatures = {
        "ContextCreate": (P,), "ContextDispose": (None, P),
        "CreateMemoryBufferWithMemoryRangeCopy": (P, S, C.c_size_t, S),
        "ParseIRInContext": (I, P, P, OUT, OUT), "DisposeModule": (None, P),
        "VerifyModule": (I, P, I, OUT), "DisposeMessage": (None, P),
        "GetDefaultTargetTriple": (P,), "GetTargetFromTriple": (I, S, OUT, OUT),
        "CreateTargetMachine": (P, P, S, S, S, I, I, I), "DisposeTargetMachine": (None, P),
        "SetTarget": (None, P, S), "CreateTargetDataLayout": (P, P),
        "SetModuleDataLayout": (None, P, P), "DisposeTargetData": (None, P),
        "CreatePassBuilderOptions": (P,), "DisposePassBuilderOptions": (None, P),
        "RunPasses": (P, P, S, P, P), "GetErrorMessage": (P, P),
        "DisposeErrorMessage": (None, P), "TargetMachineEmitToFile": (I, P, P, S, I, OUT),
    }
    for name, (result, *arguments) in signatures.items():
        try:
            fn = getattr(lib, "LLVM" + name)
        except AttributeError:
            raise ValueError(f"incompatible libLLVM: missing LLVM{name}") from None
        fn.argtypes = arguments
        fn.restype = result
    return lib


def check_status(lib, failed, message):
    detail = ""
    if message.value:
        detail = C.string_at(message).decode(errors="replace").strip()
        lib.LLVMDisposeMessage(message)
        message.value = None
    if failed:
        raise ValueError("LLVM: " + (detail or "operation failed"))


def write_object(ir, path, *, names=None):
    emit_object(native_api(names=names), ir, path)


def emit_object(lib, ir, path, *, pipeline=b"default<O2>"):
    """Emit using the same library instance that was selected by the driver."""
    with ExitStack() as cleanup:
        triple_ptr = lib.LLVMGetDefaultTargetTriple()
        cleanup.callback(lib.LLVMDisposeMessage, triple_ptr)
        triple = C.string_at(triple_ptr)
        arch = triple.split(b"-", 1)[0].decode()
        target_name = {"x86_64": "X86", "aarch64": "AArch64"}.get(arch)
        if not target_name:
            raise ValueError(f"unsupported native LLVM target: {arch}")
        for suffix in ("TargetInfo", "Target", "TargetMC", "AsmPrinter"):
            init = getattr(lib, "LLVMInitialize" + target_name + suffix, None)
            if init is None:
                raise ValueError(f"libLLVM does not include the {target_name} target")
            init.argtypes, init.restype = [], None
            init()

        context = lib.LLVMContextCreate()
        cleanup.callback(lib.LLVMContextDispose, context)
        data = ir.encode("utf-8")
        buf = lib.LLVMCreateMemoryBufferWithMemoryRangeCopy(data, len(data), b"nova.ll")
        module, message, target = P(), P(), P()
        # LLVMParseIRInContext consumes the buffer on both success and error.
        check_status(lib, lib.LLVMParseIRInContext(context, buf, C.byref(module), C.byref(message)), message)
        cleanup.callback(lib.LLVMDisposeModule, module)
        return_status_action = 2
        check_status(lib, lib.LLVMVerifyModule(module, return_status_action, C.byref(message)), message)
        check_status(lib, lib.LLVMGetTargetFromTriple(triple, C.byref(target), C.byref(message)), message)

        default_opt, reloc_pic, default_model = 2, 2, 0
        machine = lib.LLVMCreateTargetMachine(target, triple, b"generic", b"",
                                              default_opt, reloc_pic, default_model)
        if not machine:
            raise ValueError(f"LLVM: cannot create a target machine for {arch}")
        cleanup.callback(lib.LLVMDisposeTargetMachine, machine)
        layout = lib.LLVMCreateTargetDataLayout(machine)
        cleanup.callback(lib.LLVMDisposeTargetData, layout)
        lib.LLVMSetTarget(module, triple)
        lib.LLVMSetModuleDataLayout(module, layout)

        opts = lib.LLVMCreatePassBuilderOptions()
        cleanup.callback(lib.LLVMDisposePassBuilderOptions, opts)
        err = lib.LLVMRunPasses(module, pipeline, machine, opts)
        if err:
            msg = lib.LLVMGetErrorMessage(err)
            cleanup.callback(lib.LLVMDisposeErrorMessage, msg)
            raise ValueError("LLVM: " + C.string_at(msg).decode(errors="replace"))
        object_file = 1
        check_status(lib, lib.LLVMTargetMachineEmitToFile(machine, module, os.fsencode(path),
                                                         object_file, C.byref(message)), message)
