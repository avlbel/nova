"""Two small clients of popcount. Each executable uses slot zero of driver.c."""

from versus_c.bits.facts import analyze
from versus_c.bits.words import WordCompiler

TASKS = ("size", "bucket")
MODES = ("c", "cpp", "rust", "go", "goose", "base", "facts")


def source(task, mode):
    if task not in TASKS or mode not in MODES:
        raise ValueError((task, mode))
    size = task == "size"
    if mode in ("base", "facts"):
        helper = (
            """fn size(x: usize) -> int[0..65] {
    return popcount(x) + 1
}
"""
            if size
            else ""
        )
        line = (
            "dst[i] = size(xs[i])"
            if size
            else """if ks.len >= 65 {
            dst[i] = ks[popcount(xs[i])]
        } else {
            dst[i] = 0
        }"""
        )
        return (
            helper
            + f"""fn map_popcount(xs: &Array<usize>, ks: &Array<usize>, dst: &mut Array<usize>) -> usize {{
    var i: usize = 0
    while i < xs.len {{
        {line}
        i = i + 1
    }}
    return i
}}
"""
        )
    if mode in ("c", "cpp"):
        cpp = mode == "cpp"
        header = '#include <bit>\nextern "C" ' if cpp else ""
        count = "std::popcount(xs[i])" if cpp else "__builtin_popcountll(xs[i])"
        expr = count + " + 1" if size else f"n >= 65 ? ks[{count}] : 0"
        r = "" if cpp else "restrict "
        return f"""#include <stddef.h>
{header}void map_popcount(size_t n, size_t *{r}xs, size_t *{r}ks, size_t *{r}dst) {{
    for (size_t i=0; i<n; ++i) dst[i] = {expr};
}}
"""
    if mode == "rust":
        expr = (
            "xs[i].count_ones() as u64 + 1"
            if size
            else ("if n >= 65 { ks[xs[i].count_ones() as usize] } else { 0 }")
        )
        steps = "" if size else "let ks = std::slice::from_raw_parts(ks,n);"
        param = "_ks" if size else "ks"
        return f"""#[no_mangle]
pub unsafe extern "C" fn map_popcount(n: usize, xs: *const u64, {param}: *const u64, out: *mut u64) {{
    let xs = std::slice::from_raw_parts(xs,n);
    let dst = std::slice::from_raw_parts_mut(out,n);
    {steps}
    for i in 0..n {{
        dst[i] = {expr};
    }}
}}
"""
    if mode == "go":
        steps = "" if size else "ks := unsafe.Slice(k,n)"
        line = (
            "dst[i] = C.size_t(bits.OnesCount64(uint64(x))+1)"
            if size
            else ("if n >= 65 { dst[i] = ks[bits.OnesCount64(uint64(x))] } else { dst[i] = 0 }")
        )
        return f"""package main
import "C"
import "math/bits"
import "unsafe"

func main() {{}}

//export map_popcount
func map_popcount(n C.size_t, a,k,out *C.size_t) {{
    xs := unsafe.Slice(a,n)
    dst := unsafe.Slice(out,n)
    {steps}
    for i,x := range xs {{
        {line}
    }}
}}
"""
    line = (
        "dst[i] = (popcount(xs[i]) as u64) + 1;"
        if size
        else ("if ks.len >= 65 { dst[i] = ks[popcount(xs[i]) as i64]; } else { dst[i] = 0; }")
    )
    return f"""import std;
fn main() {{}}
export fn goose_map_popcount(xs: const u64[:], ks: const u64[:], dst: u64[:]) -> i64 {{
    var i: i64 = 0;
    while i < xs.len {{
        {line}
        i += 1;
    }}
    return i;
}}
"""


def lower(mode, text, algorithm="auto"):
    code = (
        analyze(text, algorithm)[0]
        if mode == "facts"
        else WordCompiler(text, algorithm).build(True)
    )
    return (
        code
        + """
void map_popcount(size_t n, size_t *xs, size_t *ks, size_t *out) {
    Array_0_usize a={.data=xs, .len=n}, k={.data=ks, .len=n}, d={.data=out, .len=n};
    if (fn_map_popcount(&a, &k, &d) != n) abort();
}
"""
    )
