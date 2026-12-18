"""One-pass Goose controls, including the original reporting kernels."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def goose(task):
    if task in ("summary", "simple"):
        src = (HERE.parent / "count/work.goose").read_text()
        return src if task == "summary" else src.replace("(hash * 31 + k) % 1000003", "hash + k")
    if task == "flights":
        return (HERE.parent / "flights/kernel.goose").read_text() + "\nfn main() {}\n"
    if task in ("scan", "scratch"):
        body = "sum += (i + 61) % 251;"
        if task == "scratch":
            body = """var j: u64 = 0;
        while j < 256 {
            sum += (i + j + 61) % 251;
            j += 1;
        }"""
        return """export fn compute(n: u64) -> u64 {
    var sum: u64 = 0;
    var i: u64 = 0;
    while i < n {
        BODY
        i += 1;
    }
    return sum;
}
fn main() {}
""".replace("BODY", body)
    typ, predicate = {
        "sign": ("i32", "x > 0"),
        "range": ("i32", "x >= 0 && x < 7"),
        "wide": ("u64", "x >= 4 && x < 11"),
        "cells": ("Cell", "x.key >= 4 && x.value >= 8"),
    }[task]
    prefix = "struct Cell { key: u64, value: u64 }\n" if task == "cells" else ""
    fn = "report" if task == "wide" else "count_rows"
    return prefix + f"""export fn {fn}(xs: const {typ}[:]) -> u64 {{
    var total: u64 = 0;
    var i: i64 = 0;
    while i < xs.len {{
        let x = xs[i];
        if {predicate} {{ total += 1; }}
        i += 1;
    }}
    return total;
}}
fn main() {{}}
"""
