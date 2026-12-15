"""Small experimental frontend. Accept only the two supported digest loops."""

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ranges01 import Unknown as UnsupportedReader
from ranges01 import binary, increment, name, need, number
from syntax01 import Parser

__all__ = ["UnsupportedReader", "parse"]


def zero(stmt):
    need(stmt.op == "var")
    k, t, x = stmt.args
    need(t == "usize" and number(x) == 0)
    return k


@dataclass(frozen=True)
class Collection:
    uses: tuple

    @classmethod
    def lower(cls, fn):
        _, params, ret, body = fn
        need(
            list(params.items())
            == [("rows", "Array<String>"), ("queries", "Array<usize>")]
        )
        need(ret == "usize" and len(body) in (4, 6))
        h = zero(body[0])
        names = set(params) | {"digest"}
        need(h not in names)
        names.add(h)
        need(
            body[-1].op == "return"
            and body[-1].args[0] is not None
            and name(body[-1].args[0]) == h
        )
        uses = []
        for i in range(1, len(body) - 1, 2):
            k = zero(body[i])
            need(k not in names)
            names.add(k)
            loop = body[i + 1]
            need(loop.op == "while")
            cond, rows, _ = loop.args
            left, end = binary(cond, "<")
            need(name(left) == k and end.op == "field" and end.args[1] == "len")
            need(len(rows) == 2 and rows[0].op == "assign")
            increment(rows[1], k)
            dest, call = rows[0].args
            need(
                name(dest) == h and call.op == "call" and name(call.args[0]) == "digest"
            )
            args = call.args[1]
            need(len(args) == 2 and name(args[1]) == h)
            row = args[0]
            need(row.op == "index" and name(row.args[0]) == "rows")
            index = row.args[1]
            if name(end.args[0]) == "rows":
                need(name(index) == k)
                uses.append("scan")
            else:
                need(name(end.args[0]) == "queries" and index.op == "index")
                need(name(index.args[0]) == "queries" and name(index.args[1]) == k)
                uses.append("at")
        need(uses in (["scan"], ["at"], ["scan", "at"]))
        return cls(tuple(uses))

    def select(self):
        return "inline" if self.uses == ("scan",) else "offsets"

    def emit(self, mode="auto"):
        if mode == "auto":
            mode = self.select()
        if mode not in ("inline", "offsets"):
            raise ValueError(mode)
        return f'#define INDEXED {int(mode == "offsets")}\n#include "layout.h"\n'


def parse(src):
    unit = Parser(src).parse()
    need(not unit.records and "digest" not in unit.functions)
    return {k: Collection.lower(f) for k, f in unit.functions.items()}
