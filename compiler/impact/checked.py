"""An opt-in snapshot for readers within one trusted pair of library sources."""
from nova01 import Compiler


class Checked:
    """Read-only by convention. Never retain one across requests."""
    __slots__ = ("code", "fns", "records", "entities")

    def __init__(self, source):
        compiler = Compiler(source)
        self.code = compiler.build(library=True)
        self.fns = compiler.fns
        self.records = compiler.records
        self.entities = compiler.entities


def definitions(source):
    return source if isinstance(source, Checked) else Checked(source)


def validated(before, after):
    """Preserve parse order and lazy checking for the original two-text API."""
    if isinstance(before, Checked) and isinstance(after, Checked):
        yield before
        yield after
        return
    for compiler in (Compiler(before), Compiler(after)):
        compiler.build(library=True)
        yield compiler
