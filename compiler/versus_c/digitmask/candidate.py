"""Single-threaded alternative emission for the closed digit scan only."""
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]))
import ir01
sys.path.insert(0,str(Path(ir01.__file__).resolve().parent / "versus_c/decimal"))
import compare
import digits01
from digits01 import WINDOW, match


@contextmanager
def compiler(mode):
    if mode=="window":
        yield
    else:
        assert mode=="mask"
        with patch.object(digits01, "lower", lower):
            yield


def mask_prefix(data, take, count, groups):
    return [
        "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
        f"const int32_t nv_take=({take});",
        f"{count}+=(size_t)nv_take;",
        *(f"nv_total_{i}+=({data}[nv_i].f_{g.field} & -nv_take);"
          for i, g in enumerate(groups)),
        "}",
    ]


# Based on digits01.lower in 82a5ceb5. The prototype only changes the
# construction of the second loop in the closed arm. Do not edit emitted C.
def lower(ir, f, *, closed_scan=mask_prefix):
    source, count, loop, (lhs, op, rhs), groups = match(ir)
    # With k < R pairs the absolute sum is at most k * 2**31.
    # After k hits |high| <= ceil(abs(sum)/R) <= k*(2**31/R).
    # Both high additions fit, and |low + x%R| <= 2*(R-1).
    # D127 and D128 give the signed remainder and suffix invariants.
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

    # For 0 < r = S mod R < R, a < r < b means the choice between
    # r and r-R inherits the sign from the as-yet unvisited prefix.
    # That prefix needs exact low digits only if the window ends early.
    open_digit = " || ".join(remain)
    bound = f"nv_pairs-nv_stop<{WINDOW} && "
    first = [
        f"while (nv_stop && {bound}({open_digit})) {{",
        "const size_t nv_i=--nv_stop;",
        f"if ({take}) {{",
        *totals,
        *update,
        "}",
        "}",
    ]
    # Closed intervals no longer need per-step signed remainders.
    # Only checked record fields, no expression evaluation on the untaken path.
    closed = closed_scan(data, take, f"v_{count.tag}", groups)
    second = [f"if ({open_digit}) {{", *scan(partial), "} else {", *closed, "}"]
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
        applied=True,
        loop=loop.site,
        variant="window",
        source=source.tag,
        comparison=dict(current=lhs, operator=op, following=rhs),
        fields=[g.field for g in groups],
        radices=[g.radix for g in groups],
        pair_limit_exclusive=min(g.radix for g in groups),
        window_pairs=WINDOW,
        fallback="checked",
    )
