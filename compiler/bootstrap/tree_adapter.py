"""Private compiler entry. Use only the B3 module built next to this file."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import struct
import unicodedata

from materialize import canonical, restore
from syntax01 import Error

if unicodedata.unidata_version != "15.0.0":
    raise SystemExit("Nova B3 requires Unicode 15.0.0")

_path = Path(__file__).with_name("@MODULE@")
try:
    _spec = spec_from_file_location("_nova_parse", _path)
    _native = module_from_spec(_spec)
    _spec.loader.exec_module(_native)
except (ImportError, OSError) as exc:
    raise SystemExit(f"cannot load Nova parser {_path.name}: {exc}") from None

BINDINGS = "@BINDINGS@" == "yes"
SCHEDULE = "@SCHEDULE@" == "yes"
PACKED = "@PACKED@" == "yes"
if BINDINGS:
    from bind_values import Targets

EXPECTED = {
    3: ":",
    4: "<",
    5: ">",
    6: "\n",
    7: ",",
    13: ".",
    14: "]",
    15: "{",
    16: "(",
    19: "=",
    20: ")",
}
ERRORS = {
    1: "expected name",
    12: "unexpected end",
    17: "expected fn, struct or entity",
    21: "invalid UTF-8 string literal",
    22: "chained comparison",
    23: "expected assignment or call",
}


def reject(items, step):
    status, at, first, split = step
    token, pos = items[at]
    if split:
        token = "="
    if status == 24:
        raise Error(pos, "conditional binding outside B4 profile", "E_B4")
    if status in (10, 11):
        message = "expected usize bound" if status == 10 else "empty integer range"
        raise Error(items[first][1], message, "E_RANGE_TYPE")
    if status in EXPECTED:
        message = f"expected {EXPECTED[status]!r}, got {token!r}"
    elif status == 2:
        message = "duplicate " + items[at - 1][0]
    else:
        message = ERRORS[status]
    raise Error(pos, message, "E_SYNTAX")


class Parser:
    """Expose the tables consumed by Compiler, not the token-editing API."""

    def __init__(self, text):
        self.text = text

    def parse(self):
        reply = _native.parse(self.text)
        if len(reply) != (9 if SCHEDULE else 8 if BINDINGS else 7):
            raise SystemExit("incompatible Nova parser extension")
        if BINDINGS:
            step, items, h, f, s, e, literals, links = reply[:8]
            if not step[0]:
                self.bindings = Targets(items, memoryview(links).cast("Q"))
                if SCHEDULE:
                    self.events = [
                        (kind, items[at][0])
                        for kind, at in struct.iter_unpack("=2Q", reply[8])
                    ]
        else:
            step, items, h, f, s, e, literals = reply
        if step[0]:
            reject(items, step)
        heads = list(struct.iter_unpack("=6Q", h))
        fields = list(struct.iter_unpack("=3Q", f))
        statements = list(struct.iter_unpack("=8Q", s))
        nodes = e if PACKED else list(struct.iter_unpack("=5Q", e))
        bodies, _ = restore(items, heads, statements, nodes, literals.__getitem__)
        self.records = {}
        self.record_positions = {}
        self.entities = set()
        self.functions = {}
        for name, lo, hi, result, body, _ in heads:
            key = items[name][0]
            kind, pos = items[name - 1]
            table = {items[i][0]: canonical(items, a, b) for i, a, b in fields[lo:hi]}
            if body:
                typ = canonical(items, result, body) if result else "void"
                self.functions[key] = (pos, table, typ, bodies[key])
            else:
                self.records[key] = table
                self.record_positions[key] = pos
                if kind == "entity":
                    self.entities.add(key)
        return self
