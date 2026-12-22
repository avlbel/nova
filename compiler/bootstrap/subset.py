"""An executable boundary for the first self-hosted library. No extra language mode."""

import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from compiler01 import Compiler, Error  # noqa: E402
from syntax01 import Node  # noqa: E402

SCALARS = {"i32", "bool", "usize"}
OPS = {
    "var",
    "let",
    "assign",
    "if",
    "while",
    "loop",
    "break",
    "continue",
    "do",
    "return",
    "binary",
    "unary",
    "literal",
    "string",
    "id",
    "field",
    "index",
    "call",
    "record",
    "init",
}


class Outside(ValueError):
    """The program can be legal Nova and still be outside this milestone."""


def nodes(value):
    if isinstance(value, Node):
        yield value
        yield from nodes(value.args)
    elif isinstance(value, (tuple, list)):
        for v in value:
            yield from nodes(v)


def check(source):
    compiler = Compiler(source)
    code = compiler.build(library=True)
    parsed = compiler.program
    if parsed.entities:
        raise Outside("entity")
    for record, fields in parsed.records.items():
        if not set(fields.values()) <= SCALARS:
            raise Outside(f"{record}: non-scalar field")
    plain = SCALARS | parsed.records.keys()
    values = plain | {"String"}
    arrays = {f"Array<{t}>" for t in plain}
    params = values | {ref + a for ref in ("&", "&mut ") for a in arrays}
    for name, (site, arguments, result, body) in parsed.functions.items():
        if not set(arguments.values()) <= params or result not in (plain | {"void"}):
            raise Outside(f"{site}: signature of {name}")
        for n in nodes(body):
            if n.op not in OPS:
                raise Outside(f"{n.pos}: {n.op}")
            if n.op in ("let", "var") and n.args[1] not in values | arrays | {None}:
                raise Outside(f"{n.pos}: binding")
            if n.op == "init" and n.args[0] not in arrays:
                raise Outside(f"{n.pos}: owner")
            if n.op == "call":
                call = n.args[0]
                if call.op == "field" and call.args[1] not in {
                    "byte",
                    "slice_bytes",
                    "push",
                }:
                    raise Outside(f"{n.pos}: method {call.args[1]}")
    return code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        check(args.source.read_text(encoding="utf-8"))
    except (Error, Outside, OSError, UnicodeError) as exc:
        print(f"{args.source}: {exc}", file=sys.stderr)
        return 1
    print("B0 OK", args.source)
    return 0


if __name__ == "__main__":
    sys.exit(main())
