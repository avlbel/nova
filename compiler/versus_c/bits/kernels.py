"""Source of every timed mapping. One external call per complete array."""
from nova01 import Compiler
from versus_c.bits.words import WordCompiler, OPS

MODES = ("c", "basic", "cpp", "rust", "go", "goose", "portable", "auto", "plain")

C = {
    "popcount": "__builtin_popcountll(x)",
    "leading_zeros": "x ? __builtin_clzll(x) : 64",
    "trailing_zeros": "x ? __builtin_ctzll(x) : 64",
    "rotate_left": "(x << k) | (x >> ((64-k)&63))",
    "rotate_right": "(x >> k) | (x << ((64-k)&63))",
}

CPP = {
    "popcount": "std::popcount(x)",
    "leading_zeros": "std::countl_zero(x)",
    "trailing_zeros": "std::countr_zero(x)",
    "rotate_left": "std::rotl(x, int(k))",
    "rotate_right": "std::rotr(x, int(k))",
}

GO = {
    "popcount": "bits.OnesCount64(x)",
    "leading_zeros": "bits.LeadingZeros64(x)",
    "trailing_zeros": "bits.TrailingZeros64(x)",
    "rotate_left": "bits.RotateLeft64(x, int(ks[i]&63))",
    "rotate_right": "bits.RotateLeft64(x, -int(ks[i]&63))",
}

GOOSE = {
    "popcount": "popcount(xs[i]) as u64",
    "leading_zeros": "clz(xs[i]) as u64",
    "trailing_zeros": "ctz(xs[i]) as u64",
    "rotate_left": "rotl(xs[i], ks[i])",
    "rotate_right": "rotr(xs[i], ks[i])",
}


def tasks(mode):
    return ("popcount",) if mode == "plain" else tuple(OPS)


def manual(mode):
    cpp = mode == "cpp"
    tag = 'extern "C" ' if cpp else ""
    r = "restrict " if mode == "c" else ""
    src = "#include <stddef.h>\n" + ("#include <bit>\n" if cpp else "")
    for name, expr in (CPP if cpp else C).items():
        shift = "size_t k = ks[i] & 63;" if OPS[name] == 2 else ""
        src += f"""{tag}void map_{name}(size_t n, size_t *{r}xs, size_t *{r}ks, size_t *{r}out) {{
    for (size_t i=0; i<n; ++i) {{
        size_t x = xs[i];
        {shift}
        out[i] = {expr};
    }}
}}
"""
    return src


def rust():
    src = ""
    for name, arity in OPS.items():
        method = "count_ones" if name == "popcount" else name
        steps = "let ks = std::slice::from_raw_parts(ks,n);" if arity == 2 else ""
        param = "ks" if arity == 2 else "_ks"
        shift = "ks[i] as u32" if arity == 2 else ""
        src += f"""#[no_mangle]
pub unsafe extern "C" fn map_{name}(n: usize, xs: *const u64, {param}: *const u64, out: *mut u64) {{
    let xs = std::slice::from_raw_parts(xs,n);
    let dst = std::slice::from_raw_parts_mut(out,n);
    {steps}
    for i in 0..n {{
        dst[i] = xs[i].{method}({shift}) as u64;
    }}
}}
"""
    return src


def go():
    src = """package main
import "C"
import "math/bits"
import "unsafe"

func main() {}
"""
    for name, expr in GO.items():
        steps = "ks := unsafe.Slice(k,n)" if OPS[name] == 2 else ""
        src += f"""
//export map_{name}
func map_{name}(n C.size_t, a,k,out *C.size_t) {{
    xs := unsafe.Slice(a,n)
    dst := unsafe.Slice(out,n)
    {steps}
    for i,v := range xs {{
        x := uint64(v)
        dst[i] = C.size_t({expr})
    }}
}}
"""
    return src


def goose():
    src = "import std;\nfn main() {}\n"
    for name, expr in GOOSE.items():
        src += f"""export fn goose_map_{name}(xs: const u64[:], ks: const u64[:], dst: u64[:]) -> i64 {{
    var i: i64 = 0;
    while i < xs.len {{
        dst[i] = {expr};
        i += 1;
    }}
    return i;
}}
"""
    return src


def nova(mode):
    src = ""
    for name in tasks(mode):
        step = ", ks[i]" if OPS[name] == 2 else ""
        body = f"dst[i] = {name}(xs[i]{step})"
        if mode == "plain":
            body = """var x = xs[i]
        var total: usize = 0
        while x > 0 {
            total = total + x % 2
            x = x / 2
        }
        dst[i] = total"""
        src += f"""fn map_{name}(xs: &Array<usize>, ks: &Array<usize>, dst: &mut Array<usize>) -> usize {{
    var i: usize = 0
    while i < xs.len {{
        {body}
        i = i + 1
    }}
    return i
}}
"""
    return src


def generated(mode, src):
    comp = Compiler(src) if mode == "plain" else WordCompiler(src, mode)
    result = comp.build(library=True)
    for name in tasks(mode):
        result += f"""
void map_{name}(size_t n, size_t *xs, size_t *ks, size_t *out) {{
    Array_0_usize a={{.data=xs, .len=n}}, k={{.data=ks, .len=n}}, d={{.data=out, .len=n}};
    if (fn_map_{name}(&a, &k, &d) != n) abort();
}}
"""
    return result


def source(mode):
    if mode in ("c", "basic", "cpp"):
        return manual(mode)
    if mode in ("auto", "portable", "plain", "swar"):
        return nova(mode)
    return {"go": go, "goose": goose, "rust": rust}[mode]()
