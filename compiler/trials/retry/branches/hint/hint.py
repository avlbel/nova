"""Private Queue diagnostic trial. Supply the compiler directory on sys.path."""
from compiler01 import Compiler
from syntax01 import Error, Parser


def _else_if(text, exc):
    if exc.code != "E_SYNTAX" or exc.message != "expected '{', got 'if'":
        return False
    # Re-lex only after rejection, outside the recursive parser. The only
    # production consuming 'else' requests a block after the closing brace.
    items = Parser(text).items
    return any(i >= 2 and token == ("if", exc.pos) and items[i-1][0] == "else"
               and items[i-2][0] == "}" for i, token in enumerate(items))


def build(text, mode, *, with_tree=False):
    """Compile the unchanged library source, optionally exposing the tree for checks."""
    if mode not in ("base", "hint"):
        raise ValueError(f"unknown diagnostic mode {mode!r}")
    try:
        unit = Compiler(text, opt_ranges=True)
    except Error as exc:
        if mode == "hint" and _else_if(text, exc):
            message = exc.message + "\nelse { if … { … } }"
            raise Error(exc.pos, message, exc.code, related=exc.related) from None
        raise
    c = unit.build(library=True)
    return (unit.program, c) if with_tree else c
