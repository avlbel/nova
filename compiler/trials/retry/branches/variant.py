"""Private grammar trial. Supply the compiler directory on sys.path."""
from compiler01 import Compiler
from syntax01 import Node, Parser

MAX_DEPTH = 64


class ElseIfParser(Parser):
    """Only the block requested immediately after an if's else may be implicit."""

    _depth = 0

    @property
    def block(self):
        # Select a bound method before the call. Calling super().block() here
        # would double the Python stack depth of every ordinary nested block.
        if self.tok == "if" and self.items[self.i - 1][0] == "else":
            return self._implicit
        return super().block

    def _implicit(self):
        if self._depth >= MAX_DEPTH:
            self.fail(f"else if nesting exceeds {MAX_DEPTH}")

        self._depth += 1
        try:
            pos = self.pos
            self.take()
            cond = self.expr(condition=True)
            body = self.block()
            other = self.block() if self.eat("else") else []
            # The enclosing statement consumes the single line terminator.
            return [Node(pos, "if", (cond, body, other))]
        finally:
            self._depth -= 1


def build(text: str, variant: str) -> str:
    if variant == "base":
        parsed = None
    elif variant == "elseif":
        parsed = ElseIfParser(text).parse()
    else:
        raise ValueError(f"unknown syntax variant: {variant!r}")
    return Compiler(text, opt_ranges=True, _parsed=parsed).build(library=True)
