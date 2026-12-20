"""Strong handwritten C and C++ reference kernels. No calls into the compiler."""

from versus_c.records.domain import module, width


def rules(case, changed=False):
    if case == "raster":
        k = 63 if changed else 31
        return f"(v * {k} + 127) / 255", f"(index * 255 + {k // 2}) / {k}"
    if case == "fare":
        return f"(v * {9 if changed else 7} + 50) / 100", "v + index"
    if module(case) == "page":
        return ("v / 192", "v % 192") if changed else ("v / 128", "v % 128")
    return "v / 1536" if changed else "v / 1024", "channel / 16"


PRODUCER = {
    "raster": "uint32_t v = (77*(x&255) + 150*(y&255) + 29*(z&255) + 128) / 256;",
    "fare": "uint32_t v = (x&4095)*(y&1023) + (z&511);",
    "page": "uint32_t v = (x&65535)*256 + (y&255) + (z&15);",
    "telemetry": """uint32_t v = (x&4095) * (y&255);
        uint32_t channel = (z&63)*64 + ((uint32_t)a[3*n+i]&63);""",
}


def manual(case, changed=False, cpp=False):
    cols = width(case)
    size = cols - 2
    first, second = rules(case, changed)
    qual = "__restrict" if cpp else "restrict"
    export = 'extern "C" ' if cpp else ""
    length = "n && i<n-1" if case == "partial" else "i<n"
    emit = "out[2*i]=v; out[2*i+1]=channel;" if size == 2 else "out[i]=v;"
    end = ""
    if case == "partial":
        end = f"""
    if(n){{
        size_t v=a[3*n-1];
        out[n-1]=v; out[2*n-1]={first}; out[3*n-1]={second};
    }}"""
    return f"""#include <stddef.h>
#include <stdint.h>
{export}void batch(size_t len, size_t *{qual} a, size_t *{qual} out) {{
    size_t n=len/{cols};
    for(size_t i=0; {length}; ++i){{
        uint32_t x=(uint32_t)a[i], y=(uint32_t)a[n+i], z=(uint32_t)a[2*n+i];
        {PRODUCER[module(case)]}
        uint32_t index={first};
        {emit}
        out[{size}*n+i]=index;
        out[{size + 1}*n+i]={second};
    }}{end}
}}
"""
