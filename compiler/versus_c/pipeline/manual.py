"""Hand-written implementations. The output comprises the record and both views."""

FORMULAS = {
    "clock": ("v / 900", "(v / 3600) * 100 + (v / 60) % 60"),
    "blend": ("(v * 255 + 32767) / 65535", "(v * 100 + 32767) / 65535"),
    "stock": ("(v + 23) / 24", "(24 - v % 24) % 24"),
}

PRODUCE = {
    "clock": """if (x>=24 || y>=60 || z>=60) { out[2*n]=i; return; }
        uint32_t v=(uint32_t)x*3600+(uint32_t)y*60+(uint32_t)z;""",
    "blend": """uint32_t w=z&15;
        uint32_t v=(((uint32_t)x&65535)*(16-w)+((uint32_t)y&65535)*w)/16;""",
    "stock": """uint32_t v=(x&4095)+(y&4095)+(z&4095);""",
}


def manual(task, staged=False, cpp=False, stages="both"):
    first, second = FORMULAS[task]
    prefix = 'extern "C" ' if cpp else ""
    promise = "__restrict " if cpp else "restrict "
    source = f"""#include <stdint.h>
#include <stddef.h>
{prefix}void batch(size_t len, const size_t *{promise}a, size_t *{promise}out) {{
    size_t n=len/3;
    for (size_t i=0; i<n; ++i) {{
        size_t x=a[i], y=a[n+i], z=a[2*n+i];
        {PRODUCE[task]}
        out[i]=v;
"""
    writes = []
    if stages in ("both", "left"):
        writes.append(f"out[n+i]={first};")
    if stages in ("both", "right"):
        writes.append(f"out[2*n+i]={second};")
    loop = """    for (size_t i=0; i<n; ++i) {
        uint32_t v=(uint32_t)out[i];
"""
    if staged:
        source += "    }\n"
        for write in writes:
            source += loop + "        " + write + "\n    }\n"
    else:
        if task == "clock" and writes:
            source += "    }\n" + loop
        for write in writes:
            source += "        " + write + "\n"
        source += "    }\n"
    return source + "}\n"
