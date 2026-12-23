"""Mixed call generation on a module with forward calls and excluded dependencies."""

from argparse import ArgumentParser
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
fn unsupported(x:String)->usize { return x.slice_bytes(0,x.byte_len).byte(0) }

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


def slices(root, exe, cc, san):
    source = """struct Bound {lo:usize
hi:usize}
fn width(x:String,r:Bound)->usize{
    let part=x.slice_bytes(r.lo,r.hi)
    return part.len
}
fn size(x:String,r:Bound)->usize{
    return width(x,r)+x.byte_len
}
"""
    selected, definitions = call_module(source, exe, require_all=True)
    assert list(selected) == ["width", "size"]
    mixed = emit_host.assemble(
        source, definitions, records=True, calls=selected, views=True
    )
    try:
        call_module(SOURCE, exe, require_all=True)
    except ValueError as exc:
        assert str(exc) == "unsupported value function: unsupported"
    else:
        raise AssertionError("ignored incomplete coverage")
    main = r"""
int main(int argc, char **argv){
    (void)argv;
    S_Bound r = {argc == 1 ? 0 : 1, argc > 2 ? SIZE_MAX : 2};
    return fn_size((NString){(const uint8_t *)"\320\226",2},r) != 3;
}
"""
    outcomes = []
    for program in (v.check(source), mixed):
        unit = probe.build(root, cc, program + main, san)
        outcomes.append([probe.observe(unit, ["1"] * i) for i in range(3)])
    assert outcomes[0] == outcomes[1], outcomes
    assert outcomes[0][0] == (0, b"", b"")
    for result, why in zip(
        outcomes[0][1:], ("UTF-8 boundary", "string slice bounds"), strict=True
    ):
        assert result == (-signal.SIGABRT, b"", f"4:14: Nova trap: {why}\n".encode()), (
            result
        )
    print("mixed views ok", flush=True)


def arrays(root, exe, cc, san, forward=False):
    from readers_check import DRIVER

    names = ["read", "checked"]
    if forward:
        from forward_check import SOURCE

        names = ["read", "index", "live", "pick", "add", "checked", "step"]
    else:
        from readers_check import SOURCE

    source = SOURCE.replace("@", "")
    selected, definitions = call_module(source, exe, readers=True)
    assert list(selected) == names

    def assemble(defs):
        return emit_host.assemble(
            source, defs, records=True, calls=selected, views=True
        )

    mixed = assemble(definitions)
    for wrong in (
        definitions.replace("S_Item *data", "size_t *data"),
        definitions.replace("size_t len", "int32_t len"),
        definitions.replace("NFrame frame;size_t len;", "size_t len;NFrame frame;"),
    ):
        try:
            assemble(wrong)
        except ValueError as exc:
            assert str(exc) == "unexpected array ABI"
        else:
            raise AssertionError("ABI mismatch accepted")
    cases = [[4, 6, 0, 1, 1], [0, 0, 0, 1, 0], [4, 6, 2, 2, 0], [0, 0, 0, 0, 1]]
    outcomes = []
    for program in (v.check(source), mixed):
        unit = probe.build(root, cc, program + DRIVER, san)
        outcomes.append([probe.observe(unit, list(map(str, case))) for case in cases])
    assert outcomes[0] == outcomes[1], outcomes
    assert [r[0] for r in outcomes[0]] == [0, -signal.SIGABRT, -signal.SIGABRT, 0]
    print("mixed forward ok" if forward else "mixed readers ok", flush=True)


def stores(root, exe, cc, san):
    import store_check as test

    selected, definitions = call_module(test.SOURCE, exe, readers=True, stores=True)
    assert list(selected) == ["run", "record", "toggle"]

    def assemble(defs):
        return emit_host.assemble(
            test.SOURCE, defs, records=True, calls=selected, views=True
        )

    mixed = assemble(definitions)
    for wrong in (
        definitions.replace("S_Item *data", "int32_t *data"),
        definitions.replace("bool *data", "size_t *data"),
        definitions.replace("size_t len", "int32_t len"),
        definitions.replace("NFrame frame;size_t len;", "size_t len;NFrame frame;"),
    ):
        try:
            assemble(wrong)
        except ValueError as exc:
            assert str(exc) == "unexpected array ABI"
        else:
            raise AssertionError("ABI mismatch accepted")
    cases = [
        (4, 3, 0, 1, 1, 0),
        (4, 3, 0, 0, 1, 1),
        (0, 0, 0, 0, 0, 1),
        (2, 1, 0, 0, 0, 1),
        (4, 3, 5, 3, 1, 0),
        (3, 1, 1, 0, 0, 1),
    ]
    for program in (v.check(test.SOURCE), mixed):
        unit = probe.build(root, cc, program + test.DRIVER, san)
        for case in cases:
            assert test.observe(unit, root / "memory", case) == test.expected(*case), (
                case
            )
    print("mixed stores ok", flush=True)


def push(root, exe, cc, san):
    import procedure_check
    import push_check
    import reborrow_check
    import store_check

    common = [
        (4, 3, 0, 1, 1, 0),
        (4, 3, 0, 0, 1, 1),
        (0, 0, 0, 0, 0, 1),
        (2, 1, 0, 0, 0, 1),
        (4, 3, 5, 3, 1, 0),
        (3, 1, 1, 0, 0, 1),
        (4, 3, 0, 1, 2, 1),
        (4, 3, 0, 0, 2, 1),
        (4, 3, 0, 0, 2, 0),
    ]
    limits = [
        (0, 0, 0, 0, 0, 0, 0, 0),
        (2, 0, 2, 0, 0, 0, 0, 0),
        (0, 0, 0, 0, 0, 0, 0, 1),
        (2, 0, 0, 0, 0, 0, 1, 1),
        (2, 0, 1, 0, 0, 0, 0, 0),
        (2, 1, 3, 0, 1, 0, 1, 0),
        (2, 1, 1, 0, 0, probe.MAX, 1, 0),
        (2, 1, 3, 0, 3, 0, 1, 0),
    ]
    for test, names, cases, observe in [
        (
            reborrow_check,
            ["run", "bump", "peek", "pair", "repeat"],
            common,
            store_check.observe,
        ),
        (
            procedure_check,
            ["run", "update", "exchange", "copy", "reverse", "noop"],
            common,
            store_check.observe,
        ),
        (push_check, ["run", "read", "extra"], limits, push_check.observe),
    ]:
        selected, definitions = call_module(
            test.SOURCE, exe, readers=True, stores=True, procedures=True
        )
        assert list(selected) == names, selected.keys()
        mixed = emit_host.assemble(
            test.SOURCE, definitions, records=True, calls=selected, views=True
        )
        unit = probe.build(root, cc, mixed + test.DRIVER, san)
        for case in cases:
            got = observe(unit, root / "memory", case)
            assert got == test.expected(*case), (case, got)
    print("mixed push ok", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--views", action="store_true")
    parser.add_argument("--readers", action="store_true")
    parser.add_argument("--forward", action="store_true")
    parser.add_argument("--stores", action="store_true")
    parser.add_argument("--push", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        arithmetic_host.build(
            exe,
            calls=True,
            views=args.views,
            readers=args.readers,
            forward=args.forward,
            stores=args.stores,
            push=args.push,
        )
        check(root, exe, "gcc", False)
        if args.readers or args.forward:
            arrays(root, exe, "gcc", False, args.forward)
        if args.stores:
            stores(root, exe, "gcc", False)
        if args.push:
            push(root, exe, "gcc", False)
        if args.views:
            slices(root, exe, "gcc", False)
