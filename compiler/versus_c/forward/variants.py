"""P2.2 only. The inputs here forward integers or flat records of integers."""
import re

from ir01 import optimize
from nova01 import Compiler
from versus_c.bounds.proof import generate
from versus_c.bounds.samples import pair
from versus_c.stream.measure import TASKS as ORIGINAL

SIGN = pair(True)
CELLS = """struct Cell {
    key: usize
    value: usize
}
""" + SIGN.replace("i32", "Cell").replace(
    "if xs[i] != 0 { buf.push(xs[i]) }",
    "let item = xs[i]\n        if item.key >= 4 { buf.push(item) }"
).replace("if buf[j] >= 0", "let entry = buf[j]\n        if entry.value >= 8")

FILTERS = {
    "sign": SIGN,
    "range": SIGN.replace("!= 0", "< 7"),
    "wide": SIGN.replace("i32", "usize").replace("!= 0", ">= 4").replace(">= 0", "< 11"),
    "cells": CELLS,
}
TASKS = {**ORIGINAL, **{name: (src, 262147, None) for name, src in FILTERS.items()}}
DECL = re.compile(r"^(\w+ forwarded);(?=\nbool sent=false; \{)", re.M)


def initialize(code):
    return DECL.sub(r"\1={0};", code)


def headers(task):
    src = TASKS[task][0]
    name = "count" if task in FILTERS else {"simple": "summary", "flights": "report"}.get(task, task)
    for stream in (False, True):
        base, _ = optimize(src, stream=stream)
        assert base.trace[name]["fused"] == stream
        mode = "stream" if stream else "ir"
        raw = base.build(True)
        yield mode, raw
        if stream and (task in FILTERS or task == "flights"):
            assert len(DECL.findall(raw)) == 1
            yield "zero", initialize(raw)
        if task in FILTERS or task in ("simple", "summary"):
            code, sites = generate(src, stream=stream)
            assert [fn for fn, _ in sites] == [name]
            yield "stream_bound" if stream else "bound", code
            if stream and task in FILTERS:
                assert len(DECL.findall(code)) == 1
                yield "zero_bound", initialize(code)
    if task == "flights":
        special = Compiler(src, opt_ranges=True, fuse_loops=True)
        code = special.build(True)
        assert special.info["report"]["record_fusion"]
        yield "record", code
