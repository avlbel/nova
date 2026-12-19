"""An opt-in library of word operations for the Nova 0.1 research frontend."""
from nova01 import Compiler
from syntax01 import Node

OPS = {"popcount": 1, "leading_zeros": 1, "trailing_zeros": 1,
       "rotate_left": 2, "rotate_right": 2}

PREAMBLE = """
#include <limits.h>
_Static_assert((SIZE_MAX == UINT32_MAX || SIZE_MAX == UINT64_MAX) &&
               sizeof(size_t)*CHAR_BIT == (SIZE_MAX == UINT32_MAX ? 32 : 64),
               "word operations require 32 or 64 value bits");
"""

PORTABLE = {
    "popcount": """size_t k = 0;
    while (x) { x &= x-1; ++k; }
    return k;""",
    "leading_zeros": """size_t k = sizeof(size_t)*CHAR_BIT;
    while (x) { x >>= 1; --k; }
    return k;""",
    "trailing_zeros": """size_t k = 0;
    if (!x) return sizeof(size_t)*CHAR_BIT;
    while (!(x & 1)) { x >>= 1; ++k; }
    return k;""",
}

BUILTIN = {
    "popcount": "__builtin_popcountll(x)",
    "leading_zeros": "x ? (size_t)__builtin_clzll(x) - (64 - sizeof(size_t)*CHAR_BIT) : sizeof(size_t)*CHAR_BIT",
    "trailing_zeros": "x ? (size_t)__builtin_ctzll(x) : sizeof(size_t)*CHAR_BIT",
}


SWAR = {
    "popcount": "",
    # Fill all bits below the leading one, then count the other bits.
    "leading_zeros": """v |= v >> 1;
    v |= v >> 2;
    v |= v >> 4;
    v |= v >> 8;
    v |= v >> 16;
    v |= v >> 32;
    v = (size_t)~v;
    """,
    # At zero the unsigned subtraction wraps. Truncate the mask to the
    # target width before counting it (32-bit usize on a 64-bit carrier).
    "trailing_zeros": "v = (size_t)(~v & (v-1));\n    ",
}


def swar(name):
    return "uint64_t v = x;\n    " + SWAR[name] + """v -= (v >> 1) & UINT64_C(0x5555555555555555);
    v = (v & UINT64_C(0x3333333333333333)) + ((v >> 2) & UINT64_C(0x3333333333333333));
    v = (v + (v >> 4)) & UINT64_C(0x0f0f0f0f0f0f0f0f);
    return (size_t)((v * UINT64_C(0x0101010101010101)) >> 56);"""


def definition(name, mode):
    args = "size_t x"
    if name in PORTABLE:
        code = swar(name) if mode == "swar" else PORTABLE[name]
        if mode == "auto":
            code = f"""#if (defined(__GNUC__) || defined(__clang__)) && ULLONG_MAX == UINT64_MAX
    return {BUILTIN[name]};
#else
    {code}
#endif"""
    else:
        args += ", size_t n"
        a, b = ("<<", ">>") if name == "rotate_left" else (">>", "<<")
        # Work in unsigned 64-bit arithmetic even on a 32-bit target. For a
        # 32-bit word the cast back discards bits above the requested ring.
        code = f"""const size_t width = sizeof(size_t)*CHAR_BIT;
    const size_t k = n % width;
    const uint64_t bits = x;
    return (size_t)((bits {a} k) | (bits {b} ((width-k) % width)));"""
    return f"static inline size_t fn_{name}({args}) {{\n    {code}\n}}\n"


def calls(tree):
    if isinstance(tree, Node):
        if tree.op == "call" and tree.args[0].op == "id":
            yield tree.args[0].args[0]
        yield from calls(tree.args)
    elif isinstance(tree, (tuple, list)):
        for item in tree:
            yield from calls(item)


class WordCompiler(Compiler):
    """Supply typed declarations for otherwise unresolved calls, using normal call checking."""

    def __init__(self, source, mode="auto"):
        if mode not in ("portable", "auto", "swar"):
            raise ValueError("expected portable, auto or swar")
        super().__init__(source)
        needed = {name for _, _, _, body in self.fns.values() for name in calls(body)}
        # Keep the parsed user module intact. Only the local resolver sees
        # the extra functions. No synthetic source lines or edited diagnostics.
        self.fns = self.fns.copy()
        for name, arity in OPS.items():
            if name in self.fns or name not in needed:
                continue
            args = dict.fromkeys(("x", "n")[:arity], "usize")
            self.fns[name] = ("library", args, "usize", ())
            prefix = "" if self.done else PREAMBLE
            self.done[name] = prefix + definition(name, mode)
            lowering = "unsigned-shifts"
            if name in PORTABLE:
                lowering = {"auto":"builtin-or-loop", "portable":"loop", "swar":"swar"}[mode]
            self.info[name] = dict(
                signature=f"({', '.join(args.values())}) -> usize",
                reads=list(args), writes=[], returns_ref_from=[],
                may_trap=False, unknown_effects=False, placement=[],
                intrinsic=dict(word="usize", lowering=lowering,
                               range=[0, 64] if arity == 1 else [0, 2**64 - 1]),
            )
