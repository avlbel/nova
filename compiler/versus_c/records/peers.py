"""Translate a single-pass layout with an optional full-word final row."""

from versus_c.records.domain import module, width
from versus_c.records.manual import rules

FORMULA = {
    "raster": "((x % 256)*77 + (y % 256)*150 + (z % 256)*29 + 128) / 256",
    "fare": "(x % 4096)*(y % 1024) + (z % 512)",
    "page": "(x % 65536)*256 + y % 256 + z % 16",
    "telemetry": "(x % 4096)*(y % 256)",
}


def peer(case, lang, changed=False):
    cols = width(case)
    count = cols - 2
    tail = case == "partial"
    cast = {"rust": "{} as u32", "go": "uint32({})", "goose": "({} as u32)"}[lang]
    word = {"rust": "({}) as usize", "go": "C.size_t({})", "goose": "{}"}[lang]

    def assign(name, expr):
        if lang == "go":
            return f"{name} := {expr};"
        return f"let {name} = {expr};"

    def store(addr, value):
        return f"dst[{addr}] = {word.format(value)};"

    lines = []
    for j in range(cols):
        lines.append(assign("xyzw"[j], cast.format(f"src[{j}*n+i]")))
    lines.append(assign("v", FORMULA[module(case)]))
    if cols == 4:
        lines.append(assign("channel", "(z % 64)*64 + w % 64"))
    first, second = rules(case, changed)
    lines += [assign("idx", first), store(f"{count}*i", "v")]
    if cols == 4:
        lines.append(store("2*i+1", "channel"))
    lines += [
        store(f"{count}*n+i", "idx"),
        store(f"{count + 1}*n+i", second.replace("index", "idx")),
    ]
    body = "\n        ".join(lines)
    rest = ""
    if tail:
        rest = f"""
    if n > 0 {{
        {assign("v", "src[3*n-1]")}
        dst[n-1] = v;
        dst[2*n-1] = {first};
        dst[3*n-1] = {second};
    }}"""
    if lang == "rust":
        limit = "n.saturating_sub(1)" if tail else "n"
        return f"""#[no_mangle]
pub unsafe extern "C" fn batch(len:usize, a:*const usize, p:*mut usize) {{
    let n = len/{cols};
    let src = std::slice::from_raw_parts(a,len);
    let dst = std::slice::from_raw_parts_mut(p,len);
    for i in 0..{limit} {{
        {body}
    }}{rest}
}}
"""
    limit = "n-1" if tail else "n"
    if lang == "go":
        return f"""package main
import "C"
import "unsafe"

//export batch
func batch(length C.size_t, a, p *C.size_t) {{
    n := int(length)/{cols}
    src := unsafe.Slice(a, int(length))
    dst := unsafe.Slice(p, int(length))
    for i:=0; i<{limit}; i++ {{
        {body}
    }}{rest}
}}
func main() {{}}
"""
    assert lang == "goose"
    return f"""export fn apply(src: const u64[:], dst: u64[:]) -> i64 {{
    let n = src.len / {cols};
    var i:i64 = 0;
    while i < {limit} {{
        {body}
        i+=1;
    }}{rest}
    return src.len;
}}
fn main() {{}}
"""
