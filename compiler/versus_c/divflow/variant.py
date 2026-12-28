"""Private copy of the preamble. Never rewrite a generated arithmetic site."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCALE = (HERE/"scale.h").read_text()
START = "static inline size_t nv_unsigned("
OLD = "return op == '/' ? x / y : x % y;"
EXPERIMENT = """if (op=='/') return x/y;
#ifdef FLOW_WIDE
            if (!__builtin_constant_p(y)) return flow_mod(x, y, flow_prepare(y));
#endif
            return x % y;"""


def recode(c_source, mode="scale"):
    if mode=="native":
        return c_source
    if mode!="scale" or c_source.count(START)!=1:
        raise ValueError("review the B4 arithmetic preamble")
    left, right = c_source.split(START)
    if right.count(OLD)!=1 or left.count(OLD)!=1:
        raise ValueError("expected separate signed and unsigned division")
    return left + SCALE + START + right.replace(OLD,EXPERIMENT)
