"""Run in the copied compiler, with either ordinary or B4 name decisions."""

from hashlib import sha256
import json
import sys

import compiler01
from ir01 import optimize
from syntax01 import Parser, Error


class WithTable(Parser):
    links = None

    def parse(self):
        from bind_values import Targets

        super().parse()
        self.bindings = Targets(self.items, self.links)
        return self


def outcome(source, ir):
    try:
        if ir:
            comp, graph = optimize(source, compact=True)
        else:
            comp = compiler01.Compiler(source)
            graph = {}
        code = comp.build(True)
        data = (code, comp.info, {k: g.dump() for k, g in graph.items()})
        return ["ok", sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()]
    except Error as err:
        return [err.code, err.pos, err.message, err.related]


if __name__ == "__main__":
    if sys.argv[1] == "bound":
        compiler01.Parser = WithTable
    for row in sys.stdin:
        text, WithTable.links = json.loads(row)
        print(json.dumps([outcome(text, False), outcome(text, True)]), flush=True)
