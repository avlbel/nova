"""Two research-only lowerings for the proven fast loop in D123."""

from select_trial import generate
from flow01 import require

VARIANTS = ("omp", "sse2")
# In the additional controls the same two loop bodies are compiled
# without the reduction directive, with and without the compiler flag.
PLAIN = ("plain", "local", "flag", "local_flag")
HEADER = "#include <emmintrin.h>\n#include <string.h>\n#include <stddef.h>\n"


def loop(variant, fields, record, array, acc, lhs, op, rhs):
    a = f"{array}->data"
    decl = []
    if variant in ("pointer", "local", "local_flag"):
        decl = [f"const {record} *const nv_base={a};"]
        a = "nv_base"
    expr = f"{a}[nv_i].f_{lhs} {op} {a}[nv_i+1].f_{rhs}"
    prefix = "size_t nv_end = nova_select_n - (nova_select_n != 0);"
    if variant in ("omp", "pointer", *PLAIN):
        return [
            prefix,
            "size_t nv_hits = 0;",
            *decl,
            *([] if variant in PLAIN else ["#pragma omp simd reduction(+:nv_hits)"]),
            "for (size_t nv_i=0; nv_i<nv_end; ++nv_i) {",
            f"nv_hits += (size_t)({expr});",
            "}",
            f"{acc}=nv_hits;",
        ]
    assert variant == "sse2"
    require(list(fields.values()) == ["i32", "i32"], "two signed fields")
    x, y = fields
    test = {
        "==": "_mm_cmpeq_epi32(nv_left,nv_right)",
        "!=": "_mm_xor_si128(_mm_cmpeq_epi32(nv_left,nv_right),_mm_set1_epi32(-1))",
        ">": "_mm_cmpgt_epi32(nv_left,nv_right)",
        "<": "_mm_cmpgt_epi32(nv_right,nv_left)",
    }[op]

    def gather(name, offset, field):
        i = int(field == y)
        return [
            f"memcpy(&nv_a, {a}+nv_i+{offset}, 16);",
            f"memcpy(&nv_b, {a}+nv_i+{offset + 2}, 16);",
            f"__m128i {name}=_mm_castps_si128(_mm_shuffle_ps(",
            "_mm_castsi128_ps(nv_a), _mm_castsi128_ps(nv_b),",
            f"_MM_SHUFFLE({i + 2},{i},{i + 2},{i})));",
        ]

    return [
        prefix,
        f'_Static_assert(sizeof({record})==8 && sizeof(size_t)==8, "LP64 pair");',
        f'_Static_assert(offsetof({record},f_{x})==0 && offsetof({record},f_{y})==4, "offsets");',
        "__m128i nv_lo=_mm_setzero_si128(), nv_hi=_mm_setzero_si128();",
        "size_t nv_i=0;",
        "for (; nv_end-nv_i>=4; nv_i+=4) {",
        "__m128i nv_a, nv_b;",
        *gather("nv_left", 0, lhs),
        *gather("nv_right", 1, rhs),
        f"__m128i nv_mask = {test};",
        "nv_lo = _mm_sub_epi64(nv_lo, _mm_unpacklo_epi32(nv_mask,nv_mask));",
        "nv_hi = _mm_sub_epi64(nv_hi, _mm_unpackhi_epi32(nv_mask,nv_mask));",
        "}",
        "__m128i nv_pair=_mm_add_epi64(nv_lo,nv_hi);",
        "uint64_t nv_parts[2];",
        "memcpy(nv_parts,&nv_pair,16);",
        f"{acc}=nv_parts[0]+nv_parts[1];",
        f"for (; nv_i<nv_end; ++nv_i) {acc} += (size_t)({expr});",
    ]


def emit(text, variant):
    assert variant in (*VARIANTS, "pointer", *PLAIN)

    def vector(*args):
        return loop(variant, *args)

    code, trace = generate(text, vector)
    used = any(row.get("selection", {}).get("count_site") for row in trace.values())
    if used and variant == "sse2":
        code = HEADER + code
    return code, trace


def flags(variant):
    return (
        ["-fopenmp-simd"] if variant in ("omp", "pointer", "flag", "local_flag") else []
    )
