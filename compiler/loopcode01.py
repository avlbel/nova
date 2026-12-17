"""Portable C and AVX2 lowering of the same small typed loop IR."""

from loopir01 import NOT

TARGET = "defined(__AVX2__) && (defined(__GNUC__) || defined(__clang__))"


def prologue(pack):
    code = f"#if {TARGET}\n#include <immintrin.h>\n"
    if pack:
        # Compact indices in stable order. One table per translation unit.
        rows = [
            ",".join(str(i) for i in range(8) if mask & (1 << i)) or "0"
            for mask in range(256)
        ]
        code += "static const uint8_t nova_lanes[256][8] = {\n"
        code += "".join("{" + row + "},\n" for row in rows) + "};\n"
    return code + "#endif\n"


def comparison(plan):
    byte = plan.element == "u8"
    width = 8 if byte else 32
    # Signed ordering after flipping the high bit for unsigned bytes.
    x = "x"
    c = plan.constant
    if byte and plan.test not in ("==", "!="):
        x = "_mm256_xor_si256(x,_mm256_set1_epi8(-128))"
        c -= 128
    if byte and c > 127:
        c -= 256
    y = f"_mm256_set1_epi{width}({c})"
    neg = plan.test in ("!=", "<=", ">=")
    op = NOT[plan.test] if neg else plan.test
    if op == "<":
        x, y = y, x
    cmp = "eq" if op == "==" else "gt"
    hit = f"_mm256_cmp{cmp}_epi{width}({x},{y})"
    return hit, neg


def mask(plan):
    byte = plan.element == "u8"
    hit, neg = comparison(plan)
    bits = (
        f"(uint32_t)_mm256_movemask_epi8({hit})"
        if byte
        else f"(uint32_t)_mm256_movemask_ps(_mm256_castsi256_ps({hit}))"
    )
    return f"({bits} ^ {'UINT32_MAX' if byte else '255u'})" if neg else bits


PACK = """
if (!hits) continue;
if (hits == 255u) {
    _mm256_storeu_si256((__m256i *)(out + used), x);
    used += 8;
    continue;
}
__m128i sel = _mm_loadl_epi64((const __m128i *)nova_lanes[hits]);
__m256i compact = _mm256_permutevar8x32_epi32(x, _mm256_cvtepu8_epi32(sel));
int k = __builtin_popcount(hits);
__m256i lanes = _mm256_cmpgt_epi32(_mm256_set1_epi32(k), _mm256_setr_epi32(0,1,2,3,4,5,6,7));
_mm256_maskstore_epi32(out + used, lanes, compact);
used += k;"""


def vector(plan):
    op = plan.op
    lanes = 32 if plan.element == "u8" else 8
    pre = post = ""
    if op == "reduce":
        pre = "__m256i partial = _mm256_setzero_si256();"
        body = f"partial = _mm256_{plan.test}_epi32(partial,x);"
        cmp = ">" if plan.test == "max" else "<"
        post = f"""int32_t lane[8];
_mm256_storeu_si256((__m256i *)lane, partial);
for (int j=0; j<8; ++j) if (lane[j] {cmp} best) best=lane[j];"""
    elif op == "map":
        body = f"""__m256i high = _mm256_set1_epi32(INT32_MAX - {plan.constant});
if (_mm256_movemask_epi8(_mm256_cmpgt_epi32(x, high))) goto original;
_mm256_storeu_si256((__m256i *)(out+i),_mm256_add_epi32(x,_mm256_set1_epi32({plan.constant})));"""
    else:
        body = (
            f"uint32_t hits = {mask(plan)};\n"
            + {
                "scan": "if (hits) return i + __builtin_ctz(hits);",
                "count": "used += __builtin_popcount(hits);",
                "filter": PACK,
            }[op]
        )
    return f"""#if {TARGET}
{pre}
for (; n-i >= {lanes}; i+={lanes}) {{
    __m256i x = _mm256_loadu_si256((const __m256i *)(data+i));
    {body}
}}
{post}
#endif"""


def lower(plan, params, backend):
    byte = plan.element == "u8"
    op = plan.op
    arg = "v_" + next(iter(params)) + ("." if byte else "->")
    lines = [
        f"size_t n={arg}len, i=0;",
        f"const {'uint8_t' if byte else 'int32_t'} *data={arg}data;",
    ]
    auto = backend == "auto"
    if auto and byte and op == "scan" and plan.test == "==":
        return f"""size_t n={arg}len;
if (!n) return 0;
const uint8_t *p=memchr({arg}data,{plan.constant},n);
return p ? (size_t)(p-{arg}data) : n;"""
    if auto and op == "filter":
        lines.append("if (n < 32) goto original;")
    if op in ("filter", "map"):
        dst = "v_" + list(params)[1]
        lines.extend(
            [
                f"int32_t *out={dst}->data;",
                f"if ({dst}->len < n || out == data) goto original;",
            ]
        )
    if op in ("filter", "count"):
        lines.append("size_t used=0;")
    if op == "reduce":
        lines.append("int32_t best=0;")
    test = f"data[i] {plan.test} {plan.constant}"
    if auto and op == "count" and not byte:
        # Count <= n. A narrower local accumulator lets the C backend
        # vectorize without widening each lane to size_t.
        lines.append(f"""if (n <= UINT32_MAX) {{
    uint32_t partial=0;
    for (; i<n; ++i) partial+=({test});
    return partial;
}}""")
    elif backend == "avx2" or (auto and op != "reduce"):
        lines.append(vector(plan))
    cmp = ">" if plan.test == "max" else "<"
    body, result = {
        "scan": (f"if ({test}) return i;", "n"),
        "count": (f"used += ({test});", "used"),
        "filter": (f"if ({test}) out[used++]=data[i];", "used"),
        "reduce": (f"if (data[i] {cmp} best) best=data[i];", "best"),
        "map": (
            f"if (data[i] > INT32_MAX - {plan.constant}) goto original;\nout[i]=data[i]+{plan.constant};",
            "n",
        ),
    }[op]
    lines.extend(["for (; i<n; ++i) {", body, "}", f"return {result};"])
    if op in ("map", "filter"):
        # A bound or overflow miss replays the original checks at source
        # positions. The prefix is deterministic and write-only, and the
        # exclusive destination cannot affect any earlier input or alias.
        lines.append("original: ;")
    return "\n".join(lines)


def emit(loop, params, backend, name, ret, args, original):
    fast = lower(loop, params, backend)
    prefix = ""
    if loop.op in ("filter", "map"):
        # Keep the original with its diagnostic locations and any prior guards.
        old = f"{ret} fn_{name}("
        prefix = original.replace(old, f"static {ret} original_{name}(", 1)
        inputs = ", ".join("v_" + x for x in params)
        fast += f"\nreturn original_{name}({inputs});"
    return prefix + f"{ret} fn_{name}({args}){{\n{fast}\n}}\n"
