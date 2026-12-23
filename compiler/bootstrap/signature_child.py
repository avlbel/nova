"""Private Python consumer. Keep names and bodies, rebuild all header types."""

import json
import sys

import compiler01
from bind_child import outcome


class Decoded(compiler01.Parser):
    def decode(self, form, atom):
        if atom >= 5:
            name = self.items[atom - 5][0]
            assert name in self.records
        else:
            name = ("void", "i32", "usize", "bool", "String")[atom]
        return (name, f"&Array<{name}>", f"&mut Array<{name}>")[form]

    def parse(self):
        super().parse()
        assert len(indices) == len(self.records) + len(self.functions)
        offset = 0
        for h, at in enumerate(indices):
            name = self.items[at][0]
            result = self.decode(*table[len(table) - len(indices) + h])
            is_fn = name in self.functions
            if is_fn:
                pos, fields, _, body = self.functions[name]
            else:
                fields = self.records[name]
                assert result == "void"
            fresh = {k: self.decode(*table[i]) for i, k in enumerate(fields, offset)}
            offset += len(fields)
            if is_fn:
                self.functions[name] = (pos, fresh, result, body)
            else:
                self.records[name] = fresh
        assert offset + len(indices) == len(table)
        return self


if __name__ == "__main__":
    if sys.argv[1] == "decode":
        compiler01.Parser = Decoded
    for row in sys.stdin:
        text, (indices, table) = json.loads(row)
        print(json.dumps([outcome(text, False), outcome(text, True)]), flush=True)
