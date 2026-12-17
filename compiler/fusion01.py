"""Experimental fixed pipeline of two private producers and a checked i32 sum."""

from dataclasses import asdict, dataclass

from loopcode01 import TARGET, comparison
from loopir01 import Loop, Unsupported, normalize, require


@dataclass(frozen=True)
class Chain:
    stages: tuple
    sites: tuple

    @property
    def monotone(self):
        # Loop IR currently allows nonnegative thresholds and addends only.
        return self.stages[0].test in (">", ">=", "==")

    def describe(self):
        return {"stages": [asdict(s) for s in self.stages], "monotone": self.monotone}


def pipeline(params, result, body, functions):
    """Recognize only single-use temporaries. Validation precedes this pass."""
    if list(params.values()) != ["&Array<i32>"] or result != "i32" or len(body) != 3:
        return None
    previous = next(iter(params))
    stages = []
    sites = []
    try:
        for stmt, kind in zip(body, ("filter", "map", "reduce")):
            if kind == "reduce":
                require(stmt.op == "return")
                call = stmt.args[0]
            else:
                require(stmt.op in ("let", "var"))
                call = stmt.args[2]
            require(call is not None and call.op == "call")
            head, args = call.args
            require(head.op == "id" and len(args) == 1)
            arg = args[0]
            require(arg.op == "unary" and arg.args[0] == "&")
            ref = arg.args[1]
            require(ref.op == "id" and ref.args[0] == previous)
            _, inputs, ret, rows = functions[head.args[0]]
            require(list(inputs.values()) == ["&Array<i32>"])
            require(ret == ("i32" if kind == "reduce" else "Array<i32>"))
            step = normalize(inputs, ret, rows, stage=True)
            require(step.op == kind)
            if kind == "reduce":
                require(step.test == "checked_sum")
            else:
                sites.append(rows[0].pos)
                previous = stmt.args[0]
            stages.append(step)
    except Unsupported:
        return None
    return Chain(tuple(stages), tuple(sites))


def blocks(pred: Loop, delta: int):
    hit, neg = comparison(pred)
    choose = "andnot" if neg else "and"
    return f"""#if {TARGET}
__m256i sums = _mm256_setzero_si256();
for (; n-i>=8; i+=8) {{
    __m256i x = _mm256_loadu_si256((const __m256i *)(data+i));
    __m256i y = _mm256_add_epi32(x,_mm256_set1_epi32({delta}));
    __m256i selected = _mm256_{choose}_si256({hit},y);
    __m256i lo = _mm256_cvtepu32_epi64(_mm256_castsi256_si128(selected));
    __m256i hi = _mm256_cvtepu32_epi64(_mm256_extracti128_si256(selected,1));
    sums = _mm256_add_epi64(sums,_mm256_add_epi64(lo,hi));
}}
uint64_t partial[4];
_mm256_storeu_si256((__m256i *)partial,sums);
for (size_t j=0;j<4;++j) total+=partial[j];
#endif"""


def emit_fused(chain, name, backend, original):
    pred, transform, _ = chain.stages
    delta = transform.constant
    a, b = chain.sites
    # Keep both stack reservations and their original diagnostics. The
    # source loops allocate separate root frames. No element must be written.
    old = original.replace(f"int32_t fn_{name}(", f"static int32_t staged_{name}(", 1)
    check = f"data[i] {pred.test} {pred.constant}"
    if chain.monotone:
        # n <= UINT32_MAX. Each selected result is in [0, UINT32_MAX-1]
        # even if it overflows i32. Their sum fits u64. Any bad map or
        # prefix implies a bad total. Replay for the exact first trap.
        vector = blocks(pred, delta) if backend in ("auto", "avx2") else ""
        loop = f"""uint64_t total=0;
{vector}
for (;i<n;++i) {{
    uint32_t shifted=(uint32_t)data[i]+{delta}u;
    total+=({check}) ? shifted : 0;
}}
int ok=total<=INT32_MAX;"""
    else:
        # Cancellation could hide a prefix overflow. Keep source order
        # and replay on any candidate trap (a later map may fail first).
        loop = f"""int64_t total=0;
int ok=1;
for (;i<n;++i) {{
    if ({check}) {{
        int64_t shifted=(int64_t)data[i]+{delta};
        total+=shifted;
        if (shifted>INT32_MAX || total<INT32_MIN || total>INT32_MAX) {{
            ok=0;
            break;
        }}
    }}
}}"""
    return (
        old
        + f"""int32_t fn_{name}(Array_0_i32 *src) {{
size_t n=src->len, i=0;
if (n>NOVA_LIMIT(int32_t)) return staged_{name}(src);
Array_0_i32 a=open_Array_0_i32(NULL,"{a}");
Array_0_i32 b=open_Array_0_i32(NULL,"{b}");
const int32_t *data=src->data;
{loop}
leave_frame(&b.frame);
leave_frame(&a.frame);
if (!ok) return staged_{name}(src);
return (int32_t)total;
}}
"""
    )
