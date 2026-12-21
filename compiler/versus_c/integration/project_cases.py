"""Two independent multi-column tasks. Equal-length input/output buffers."""

from random import Random

from versus_c.records.bench import invoke
from versus_c.records.domain import ORDERS, pack, TOP

COLUMNS = {"clock": 6, "shelf": 2}


def data(key, rows):
    # Only the first two (clock) or first (shelf) input columns are used.
    n = len(rows)
    src = pack(rows)
    if key == "shelf":
        records = [12 * (row[0] % 2048) + 5 for row in rows]
        return src, records + [x // 37 for x in records]
    stamps = [(t % 86400, k % 257, t) for t, k, *_ in rows]
    values = [(t // 60, t % 60, k) for t, k, _ in stamps]
    assert len(src) == n * 6
    return src, [v for stamp in stamps for v in stamp] + pack(values)


def verify(key, exe, kernel):
    for n in (0, 1, 2, 3, 5, 7, 8, 15, 16, 31, 32, 127, 256, 511, 1025):
        edge = [TOP, 0, 1, 256, 257, 2047, 2048, 86399, 86400, 2**32 - 1, 2**32]
        rng = Random(n + 23)
        rows = [
            tuple([edge[i]] * COLUMNS[key])
            if i < len(edge)
            else tuple(rng.getrandbits(64) for _ in range(COLUMNS[key]))
            for i in range(n)
        ]
        xs, ys = data(key, rows)
        assert invoke(exe, xs)[0] == ys, (key, n, kernel.mode)


def samples(key, sizes, seed):
    result = {}
    for n, reps in sizes.items():
        rng = Random(seed + COLUMNS[key] * 100000 + n)
        pattern = [
            tuple(rng.getrandbits(64) for _ in range(COLUMNS[key]))
            for _ in range(max(8, n // 8))
        ]
        rows = (pattern * (1 + n // len(pattern)))[:n]
        mod = 86400 if key == "clock" else 2048
        forms = (rows, rng.sample(rows, n), sorted(rows, key=lambda r: r[0] % mod))
        for order, items in zip(ORDERS, forms, strict=True):
            result[f"{n}-{order}"] = (*data(key, items), reps)
    return result


def bridge(key):
    if key == "shelf":
        return """
_Static_assert(sizeof(S_Bin)==sizeof(size_t),"bin");
void batch(size_t len,size_t *restrict a,size_t *restrict out) {
    size_t n=len/2;
    Array_0_usize keys={.data=a,.len=n},zones={.data=out+n,.len=n};
    Array_0_Bin bins={.data=(S_Bin *)out,.len=n};
    if(fn_classify(&keys,&bins,&zones)!=n) abort();
}
"""
    return """
_Static_assert(sizeof(S_Stamp)==3*sizeof(size_t),"stamp");
void batch(size_t len,size_t *restrict a,size_t *restrict out) {
    size_t n=len/6;
    Array_0_usize times={.data=a,.len=n},ids={.data=a+n,.len=n};
    Array_0_Stamp rows={.data=(S_Stamp *)out,.len=n};
    Array_0_usize m={.data=out+3*n,.len=n},s={.data=out+4*n,.len=n},c={.data=out+5*n,.len=n};
    if(fn_split(&times,&ids,&rows,&m,&s,&c)!=n) abort();
}
"""


def manual(key, mode):
    body = """
        uint32_t v = (uint32_t)(a[i] % 2048) * 12 + 5;
        out[i] = v;
        out[n+i] = v/37;
"""
    if key == "clock":
        body = """
        uint32_t t = (uint32_t)(a[i] % 86400);
        uint32_t k = (uint32_t)(a[n+i] % 257);
        out[3*i]=t; out[3*i+1]=k; out[3*i+2]=a[i];
        out[3*n+i]=t/60; out[4*n+i]=t%60; out[5*n+i]=k;
"""
    if mode == "wide":
        body = body.replace("uint32_t", "size_t")
    extra = 'extern "C" ' if mode == "cpp" else ""
    r = "__restrict" if mode == "cpp" else "restrict"
    return f"""#include <stdint.h>
#include <stddef.h>
{extra}void batch(size_t len,size_t *{r} a,size_t *{r} out) {{
    size_t n=len/{COLUMNS[key]};
    for(size_t i=0;i<n;++i) {{{body}    }}
}}
"""


def peer(key, mode):
    n = COLUMNS[key]
    cast = {"rust": "({}) as u32", "go": "uint32({})", "goose": "(({}) as u32)"}[mode]
    word = {"rust": "({}) as usize", "go": "C.size_t({})", "goose": "{}"}[mode]
    var = "{} := {};" if mode == "go" else "let {} = {};"
    if key == "shelf":
        lines = [var.format("v", cast.format("a[i] % 2048") + " * 12 + 5")]
        outputs = (("i", "v"), ("n+i", "v/37"))
    else:
        lines = [
            var.format("t", cast.format("a[i] % 86400")),
            var.format("k", cast.format("a[n+i] % 257")),
            "dst[3*i+2] = a[i];",
        ]
        outputs = (
            ("3*i", "t"),
            ("3*i+1", "k"),
            ("3*n+i", "t/60"),
            ("4*n+i", "t%60"),
            ("5*n+i", "k"),
        )
    body = "\n        ".join(
        lines + [f"dst[{i}] = {word.format(x)};" for i, x in outputs]
    )
    if mode == "rust":
        return f"""#[no_mangle]
pub unsafe extern "C" fn batch(len:usize, src:*const usize, p:*mut usize) {{
    let n = len/{n};
    let a = std::slice::from_raw_parts(src,len);
    let dst = std::slice::from_raw_parts_mut(p,len);
    for i in 0..n {{
        {body}
    }}
}}
"""
    if mode == "go":
        return f"""package main
import "C"
import "unsafe"

//export batch
func batch(length C.size_t, src, p *C.size_t) {{
    n := int(length)/{n}
    a := unsafe.Slice(src, int(length))
    dst := unsafe.Slice(p, int(length))
    for i:=0; i<n; i++ {{
        {body}
    }}
}}
func main() {{}}
"""
    return f"""export fn apply(a: const u64[:], dst: u64[:]) -> i64 {{
    let n = a.len / {n};
    var i:i64 = 0;
    while i<n {{
        {body}
        i+=1;
    }}
    return a.len;
}}
fn main() {{}}
"""
