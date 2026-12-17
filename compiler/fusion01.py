"""Fuse linear, single-use i32 producers and a scalar consumer after validation."""

from dataclasses import asdict, dataclass

from loopcode01 import TARGET, comparison
from loopir01 import Loop, Unsupported, normalize, require

MIN = -(2**31)
MAX = 2**31 - 1


def select(ranges, op, k):
    """Intersect disjoint closed intervals in original input coordinates."""
    cuts = {
        "==": [(k, k)],
        "!=": [(MIN, k - 1), (k + 1, MAX)],
        "<": [(MIN, k - 1)],
        "<=": [(MIN, k)],
        ">": [(k + 1, MAX)],
        ">=": [(k, MAX)],
    }[op]
    return tuple(
        (max(a, c), min(b, d))
        for a, b in ranges
        for c, d in cuts
        if max(a, c) <= min(b, d)
    )


def union(ranges):
    merged = []
    for lo, hi in sorted(ranges):
        if merged and merged[-1][1] + 1 >= lo:
            a, b = merged.pop()
            lo, hi = a, max(b, hi)
        merged.append((lo, hi))
    return tuple(merged)


@dataclass(frozen=True)
class Chain:
    stages: tuple
    sites: tuple
    live: tuple
    traps: tuple
    delta: int

    @property
    def monotone(self):
        return all(lo + self.delta >= 0 for lo, _ in self.live)

    def describe(self):
        return {
            "stages": [asdict(s) for s in self.stages],
            "monotone": self.monotone,
            "accepted": self.live,
            "overflow": self.traps,
            "add": self.delta,
        }


def compose(stages, sites):
    live = ((MIN, MAX),)
    traps = []
    delta = 0
    for step in stages[:-1]:
        if not live:
            break
        if step.op == "filter":
            live = select(live, step.test, step.constant - delta)
        else:
            delta += step.constant
            # A later filter must never erase an earlier map failure.
            traps.extend(select(live, ">", MAX - delta))
            live = select(live, "<=", MAX - delta)
    return Chain(tuple(stages), tuple(sites), live, union(traps), delta)


def pipeline(params, result, body, functions):
    """Every temporary must feed exactly the next call, with no other effects."""
    if (
        list(params.values()) != ["&Array<i32>"]
        or result not in ("i32", "usize")
        or len(body) < 2
    ):
        return None
    previous = next(iter(params))
    stages = []
    sites = []
    try:
        for index, stmt in enumerate(body):
            last = index == len(body) - 1
            if last:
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
            require(ret == (result if last else "Array<i32>"))
            step = normalize(inputs, ret, rows, stage=True)
            if last:
                require(
                    (
                        ret == "i32"
                        and step.op == "reduce"
                        and step.test in ("min", "max", "checked_sum")
                    )
                    or (ret == "usize" and step.op in ("count", "scan"))
                )
            else:
                require(step.op in ("filter", "map"))
                sites.append(rows[0].pos)
                previous = stmt.args[0]
            stages.append(step)
    except Unsupported:
        return None
    return compose(stages, sites)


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


def condition(ranges):
    """Unsigned interval test avoids signed overflow across zero."""
    parts = []
    for lo, hi in ranges:
        if lo == MIN:
            parts.append(f"x<={hi}")
        elif hi == MAX:
            parts.append(f"x>={lo}")
        elif lo == hi:
            parts.append(f"x=={lo}")
        else:
            parts.append(f"(uint32_t)x-(uint32_t)({lo})<={hi - lo}u")
    return "(" + " | ".join(f"({p})" for p in parts) + ")" if parts else "0"


def sum_loop(chain, backend):
    # A nonnegative sum can encode a failed map as an out-of-range term.
    # With delta <= INT32_MAX even failed terms fit u32. n <= UINT32_MAX.
    combined = chain.delta <= MAX
    terms = union(chain.live + chain.traps) if combined else chain.live
    vector = ""
    if backend in ("auto", "avx2") and combined and len(terms) == 1:
        lo, hi = terms[0]
        if hi == MAX or lo == hi:
            vector = blocks(
                Loop("filter", "i32", ">=" if hi == MAX else "==", lo), chain.delta
            )
    guard = "" if combined else f"bad |= {condition(chain.traps)};"
    return f"""uint64_t total=0;
{vector}
for (;i<n;++i) {{
    int32_t x=data[i];
    {guard}
    uint32_t shifted=(uint32_t)x+{chain.delta & 0xFFFFFFFF}u;
    // Mask the term before widening. GCC 14.2 can miscompile a
    // conditional widening reduction with compound AVX-512 masks.
    total+=shifted & (0u-(uint32_t){condition(terms)});
}}
bad |= total>INT32_MAX;"""


def loop_code(chain, backend):
    sink = chain.stages[-1]
    if sink.test == "checked_sum" and chain.monotone:
        return sum_loop(chain, backend)
    live = condition(chain.live)
    guard = f"bad |= {condition(chain.traps)};"
    if sink.op in ("count", "scan"):
        match = condition(select(chain.live, sink.test, sink.constant - chain.delta))
        initial = "size_t total=0;"
        if sink.op == "count":
            update = f"total+={match};"
        else:
            # The index is in the filtered array. Keep looking for traps
            # in all producers even after the consumer has stopped.
            initial += " int found=0;"
            if chain.traps:
                update = f"if(!found) {{ found={match}; total+=({live} & !found); }}"
            else:
                initial = "size_t total=0;"
                update = f"if({match}) break; total+={live};"
    else:
        initial = "int64_t total=0;"
        if sink.test == "checked_sum":
            update = (
                f"int64_t term=((int64_t)x+{chain.delta}LL)*(int64_t){live}; "
                "total+=term; if(total<INT32_MIN || total>INT32_MAX) { bad=1; break; }"
            )
        else:
            op = ">" if sink.test == "max" else "<"
            update = (
                f"int64_t term={live} ? (int64_t)x+{chain.delta}LL : 0; "
                f"if(term{op}total) total=term;"
            )
    return f"""{initial}
for (;i<n;++i) {{
    int32_t x=data[i];
    {guard}
    {update}
}}"""


def frame_checks(sites, elide):
    if elide:
        locations = ", ".join(f'"{site}"' for site in sites)
        return f"""if (ready_Array_0_i32 < {len(sites)}) {{
    static const char *const sites[] = {{{locations}}};
    ensure_Array_0_i32({len(sites)}, sites);
}}"""
    opens = "\n".join(
        f'Array_0_i32 a{j}=open_Array_0_i32(NULL,"{site}");'
        for j, site in enumerate(sites)
    )
    closes = "\n".join(
        f"leave_frame(&a{j}.frame);" for j in reversed(range(len(sites)))
    )
    return opens + "\n" + closes


def emit_fused(chain, name, backend, original, *, elide=False):
    ret = "size_t" if chain.stages[-1].op in ("scan", "count") else "int32_t"
    old = original.replace(f"{ret} fn_{name}(", f"static {ret} staged_{name}(", 1)
    # Speculate on pure reads first. On any failure replay before opening
    # frames, so earlier stack errors and earlier stages take priority.
    return (
        old
        + f"""{ret} fn_{name}(Array_0_i32 *src) {{
size_t n=src->len, i=0;
if (n>NOVA_LIMIT(int32_t)) return staged_{name}(src);
const int32_t *data=src->data;
int bad=0;
{loop_code(chain, backend)}
if (bad) return staged_{name}(src);
{frame_checks(chain.sites, elide)}
return ({ret})total;
}}
"""
    )
