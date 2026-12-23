"""Mixed call generation on a module with forward calls and excluded dependencies."""

from pathlib import Path
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host
import emit_host
from call_parts import call_module
import verify as v

SOURCE = """struct Pair { x: i32
    y: i32 }
fn front(p:Pair)->i32 { return mid(p) }
fn parent(x:String)->usize { return unsupported(x) }
fn unsupported(x:String)->usize { return x.byte(0) }

// The position of each error must survive selection.
fn mid(p:Pair)->i32 {
    return div(p.x) + 12 / p.y
}
fn div(x:i32)->i32 { return 12 / x }
"""


def check(root, exe, cc, san):
    expected = ["front", "mid", "div"]
    assert not {"front", "mid"}.intersection(emit_host.records_module(SOURCE)[1])
    selected, definitions = call_module(SOURCE, exe)
    assert list(selected) == expected, selected
    mixed = emit_host.assemble(SOURCE, definitions, records=True, calls=selected)
    for wrong in (
        definitions + definitions,
        definitions.replace("fn_front", "fn_other"),
        definitions.replace("S_Pair", "S_Pairs"),
    ):
        try:
            emit_host.assemble(SOURCE, wrong, records=True, calls=selected)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid substitution")
    main = """
int main(int argc, char **argv){
    (void)argv;
    S_Pair pair = {argc % 2 ? 3 : 0, argc < 3 ? 4 : 0};
    return fn_front(pair) != 7;
}
"""
    outcomes = []
    for program in (v.check(SOURCE), mixed):
        unit = probe.build(root, cc, program + main, san)
        outcomes.append([probe.observe(unit, ["1"] * i) for i in range(4)])
    assert outcomes[0] == outcomes[1], outcomes
    ok, first, second, both = outcomes[0]
    assert ok == (0, b"", b"")
    assert first == both and first[0] == -signal.SIGABRT
    assert first[2].startswith(b"11:29:") and first[2].endswith(b"zero divisor\n")
    assert second[0] == -signal.SIGABRT and second[2].startswith(b"9:")
    print("mixed calls ok", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        arithmetic_host.build(exe, calls=True)
        check(root, exe, "gcc", False)
