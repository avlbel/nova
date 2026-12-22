"""One comparison per pair. Compose a suffix of signed digit transitions."""

from wide_sum import SumOutput, match, generate

VARIANTS = ("interval", "window")
WINDOW = 1024


def lower(ir, f, variant):
    source, count, loop, (lhs, op, rhs), groups = match(ir)
    start, end = f.statement_lines[ir.sites[loop.id]]
    data = f"v_{source.tag}->data"
    take = f"{data}[nv_i].f_{lhs} {op} {data}[nv_i+1].f_{rhs}"
    prefix = [
        f"const size_t nv_n=v_{source.tag}->len;",
        "const size_t nv_pairs=nv_n-(nv_n!=0);",
        f"if (nv_pairs < {min(g.radix for g in groups)}) {{",
        "size_t nv_stop=nv_pairs;",
    ]
    totals = [f"++v_{count.tag};"]
    remain = []
    update = []
    partial = []
    finish = []
    for i, g in enumerate(groups):
        high, low, x, r = (
            f"v_{g.high}",
            f"v_{g.low}",
            f"{data}[nv_i].f_{g.field}",
            g.radix,
        )
        total, d, a, b = (f"nv_{name}_{i}" for name in ("total", "delta", "a", "b"))
        prefix.append(f"int64_t {total}=0,{d}=0,{a}=0,{b}={r};")
        totals.append(f"{total}+={x};")
        remain.append(f"{a}+1<{b}")
        # Values at or above the old b have already chosen the negative sign.
        update.extend(
            [
                "{",
                f"{d} += {x}%{r};",
                f"const int64_t nv_max={d}<{b}?{d}:{b}-1;",
                f"if ({a}<nv_max) {a}=nv_max;",
                f"if ({b}>{d}+{r}) {b}={d}+{r};",
                f"if ({b}<={a}) {b}={a}+1;",
                "}",
            ]
        )
        partial.append(f"{low}=({low}+{x}%{r})%{r};")
        finish.extend(
            [
                "{",
                f"const int32_t nv_r=(int32_t)((uint64_t){total}&{r - 1});",
                f"{low}=(nv_r>={b} || (nv_r>{a} && {low}<0))?nv_r-{r}:nv_r;",
                f"{high}=(int32_t)(({total}-{low})/{r});",
                "}",
            ]
        )

    def scan(extra):
        return [
            "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
            f"if ({take}) {{",
            *totals,
            *extra,
            "}",
            "}",
        ]

    open_digit = " || ".join(remain)
    bound = f"nv_pairs-nv_stop<{WINDOW} && " if variant == "window" else ""
    first = [
        f"while (nv_stop && {bound}({open_digit})) {{",
        "const size_t nv_i=--nv_stop;",
        f"if ({take}) {{",
        *totals,
        *update,
        "}",
        "}",
    ]
    second = scan([])
    if variant == "window":
        second = [f"if ({open_digit}) {{", *scan(partial), "} else {", *second, "}"]
    code = [
        *f.lines[:start],
        *prefix,
        *first,
        *second,
        *finish,
        "} else {",
        *f.lines[start:end],
        "}",
        *f.lines[end:],
    ]
    return code, dict(
        loop=loop.site, radices=[g.radix for g in groups], variant=variant
    )


class IntervalOutput(SumOutput):
    transform = staticmethod(lower)


def emit(text, variant):
    assert variant in VARIANTS
    return generate(text, variant, backend=IntervalOutput)
