"""Opt-in executable profile for checked C11 libraries. No new Nova operations."""
from pathlib import Path

from syntax01 import Error, simple

SIGNATURES = {
    "start": ((), "State"),
    "feed": (("State", "&Array<usize>", "&mut Array<usize>"), "State"),
    "finish": (("State", "&mut Array<usize>"), "usize"),
}


def validate(program):
    # The C representations of shared and exclusive borrows are identical.
    # Check the typed library's declarations, not the C it happened to emit.
    if "main" in program.functions:
        raise Error(program.functions["main"][0], "--stream supplies main", "E_STREAM")
    if ("State" not in program.records or "State" in program.entities or
            not all(t in simple for t in program.records["State"].values())):
        raise Error(program.record_positions.get("State", "EOF"),
                    "expected struct State with only usize, bool or i32 fields", "E_STREAM")
    for name, (types, result) in SIGNATURES.items():
        fn = program.functions.get(name)
        if fn is None or tuple(fn[1].values()) != types or fn[2] != result:
            raise Error(fn[0] if fn is not None else "EOF",
                        f"expected fn {name}({', '.join(types)}) -> {result}", "E_STREAM")


def executable(library):
    return library + "\n" + Path(__file__).with_suffix(".h").read_text(encoding="utf-8")
