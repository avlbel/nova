"""Inputs, independent byte-level model and peers for three selection predicates."""

from array import array
from pathlib import Path
from random import Random

HERE = Path(__file__).parent
KINDS = ("flags", "interval", "adjacent")
LOW = -(1 << 31)
HIGH = (1 << 31) - 1
HEADER = (HERE / "compact_abi.h").read_text()


def word(i, j):
    return ((j & 0xFFFFFFFF) << 32) | i


def model(kind, x):
    def stock(y):
        return (y >> 32) - ((y >> 63) << 32)

    if kind == "flags":
        kept = [y for y in x if y & 256]
    elif kind == "interval":
        kept = [y for y in x if -9 <= stock(y) <= 19]
    else:
        assert kind == "adjacent"
        kept = [a for a, b in zip(x, x[1:]) if stock(a) != stock(b)]
    return array("Q", [len(kept), *kept, *x[len(kept) :]])


def inputs(kind, n, fraction):
    rng = Random(201415 + n * 8 + fraction)
    m = max(0, n - (kind == "adjacent"))
    regular = [(i + 1) * fraction // 8 != i * fraction // 8 for i in range(m)]
    indices = list(range(m))
    rng.shuffle(indices)
    random_order = indices.copy()
    prefix = sorted(range(m), key=lambda j: not regular[j])
    payload = []
    if kind == "flags":
        for i, yes in enumerate(regular):
            bits = (i & 1) | (yes << 8) | ((i >> 1 & 1) << 16) | ((i >> 2 & 1) << 24)
            payload.append(word(bits, i - 100))
    if kind == "interval":
        for i, yes in enumerate(regular):
            value = (
                rng.choice((-9, 0, 19, rng.randint(-9, 19)))
                if yes
                else rng.choice((LOW, -10, 20, HIGH))
            )
            payload.append(word(i, value))
    for label, seq in (
        ("random", random_order),
        ("prefix", prefix),
        ("regular", range(m)),
    ):
        if kind == "adjacent":
            # Make the transition mask exact, without changing record identity.
            rows = array("Q")
            if n:
                stock = LOW
                rows.append(word(0, stock))
                for i, j in enumerate(seq, 1):
                    if regular[j]:
                        stock = HIGH if stock == LOW else LOW
                    rows.append(word(i, stock))
        else:
            rows = array("Q", (payload[j] for j in seq))
        yield label, rows


def boundaries(kind):
    for stocks in (
        [],
        [LOW],
        [HIGH],
        [0, 0],
        [1, 2],
        [-10, -9, 19, 20, 20, 0],
        [1] * 17,
        [0, 1, 1, LOW, HIGH] * 9,
    ):
        bits = [
            i if kind != "flags" else sum(((i >> k) & 1) << (k * 8) for k in range(4))
            for i in range(len(stocks))
        ]
        yield array("Q", (word(i, s) for i, s in zip(bits, stocks, strict=True)))


def header(kind):
    if kind != "flags":
        return HEADER
    return "#include <stdbool.h>\n" + HEADER.replace(
        "int32_t f_id, f_stock;", "bool f_x, f_enabled, f_y, f_z; int32_t f_stock;"
    ).replace("offsetof(Item_g, id_g)==0", "offsetof(Item_g, enabled_g)==1").replace(
        "#define STOCK(x) ((x).stock_g)", "#define FLAG(a) ((a).enabled_g)"
    ).replace("#define STOCK(x) ((x).f_stock)", "#define FLAG(a) ((a).f_enabled)")


def driver(kind):
    check = {
        "flags": "FLAG(source[i])",
        "interval": "STOCK(source[i])>=-9 && STOCK(source[i])<=19",
        "adjacent": "i<n && STOCK(source[i+1])!=STOCK(source[i])",
    }[kind]
    return (
        (HERE / "compact_driver.c")
        .read_text()
        .replace('#include "compact_abi.h"', header(kind))
        .replace("STOCK(source[i])>0", check)
        .encode()
    )


def c_source(kind, mode):
    head = header(kind)
    predicate = {
        "flags": "p[i].f_enabled",
        "interval": "p[i].f_stock > -10 && p[i].f_stock < 20",
        "adjacent": "i+1<n && p[i].f_stock!=p[i+1].f_stock",
    }[kind]
    if mode == "cpp":
        head = (
            head.replace("_Static_assert", "static_assert")
            + '\n#include <algorithm>\nextern "C" '
        )
        if kind == "adjacent":
            # Compare before writing and keep the last member, except the final run.
            body = """auto dst=p;
    for (size_t i=1;i<n;i++)
        if (p[i-1].f_stock!=p[i].f_stock) *dst++=p[i-1];
    return finish(a,dst-p);"""
        else:
            pred = predicate.replace("p[i]", "x")
            body = f"""auto end=std::remove_if(p,p+n,[](const S_Item &x) {{ return !({pred}); }});
    return finish(a,end-p);"""
    else:
        skip = (
            "while (write<n && ("
            + predicate.replace("[i]", "[write]").replace("i+1", "write+1")
            + ")) ++write;"
            if mode == "skip"
            else ""
        )
        body = f"""size_t write=0;
    {skip}
    for (size_t i=write;i<n;i++)
        if ({predicate}) p[write++]=p[i];
    return finish(a,write);"""
    return (
        head
        + f"""size_t fn_work(Array_0_Item *a) {{
    S_Item *p=a->data;
    size_t n=a->len;
    {body}
}}
"""
    )


def source(kind, mode):
    if mode in ("c", "cpp", "skip"):
        return c_source(kind, mode)
    if mode in ("goose", "rust"):
        text = (
            HERE / ("compact.goose" if mode == "goose" else "compact.rs")
        ).read_text()
        if kind == "flags":
            text = text.replace("id: i32", "x: bool, enabled: bool, y: bool, z: bool")
        length = "items.len()" if mode == "rust" else "items.len"
        condition = {
            "flags": "item.enabled",
            "interval": "item.stock > -10 && item.stock < 20",
            "adjacent": f"read + 1 < {length} && item.stock != items[read + 1].stock",
        }[kind]
        return text.replace("item.stock > 0", condition)
    from versus_c.llvm01.stage_cases import sources

    return sources()[kind]


def sanitize_ir(ir):
    """Add ASan to the single driver target, preserving function attributes."""
    lines = ir.splitlines(keepends=True)
    (index,) = [
        i
        for i, line in enumerate(lines)
        if line.startswith("define ") and " @fn_work(" in line
    ]
    assert lines[index].endswith(" {\n")
    lines[index] = lines[index][:-3] + " sanitize_address {\n"
    return "".join(lines)
