"""Run the continuation observer through the actual one-process JSON contract."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import flow_kit
import loan_check as loans
import names_check
import path_check as path
import refs_check as refs
import refs_calls as calls
import refs_records as records
import verify as v


def program():
    names = ("paths.nova", "rank.nova", "indexed.nova", "span.nova", "unit_moves.nova",
             "substitute.nova", "record_roots.nova", "report_paths.nova")
    return loans.program() + "".join((v.HERE / name).read_text() for name in names)


def previous():
    changed = {
        b"fn f(z:&i32,a:&i32,flag:bool)->&i32{\nlet v=Array<i32>()\nlet q=v\nif flag{let r=&v[0]}\nreturn a}": "E_MOVE",
        b"fn f(z:&i32)->&i32{\nlet v=Array<i32>()\nlet r=&v[0]\nif true{let b=v}\nreturn r}": "E_BORROW",
    }
    for raw, answer in loans.previous():
        if raw in changed:
            assert answer is None
            answer = path.cases.full(raw.decode())
            assert answer[0] == changed.pop(raw)
        yield raw, answer
    for _, text, answer in loans.cases.cases():
        raw = text.encode()
        if raw in changed:
            assert answer is None
            answer = path.cases.full(text)
            assert answer[0] == changed.pop(raw)
        yield raw, answer
    assert not changed


def chain(n):
    body = ["fn f(z:&i32)->&i32{", "let v=Array<i32>()", "let r=&v[0]", "if false{}"]
    name = "v"
    for i in range(n):
        body.append(f"let v{i}={name}")
        name = f"v{i}"
    body.append("return z}")
    return "\n".join(body)


def limits(legacy=False):
    # The suffix after transfer i has n-i statements, including return.
    # No read of an earlier owner or of r lets the pass stop early.
    last = None
    for n in range(100, 301):
        text = chain(n)
        size = len(path.cases.loans.base.flow.straight.tokens(text))
        if n * (n + 1) // 2 <= 16 * size:
            last = n
            continue
        assert last == n - 1
        for count in (last, n, n + 1):
            src = chain(count)
            answer = path.cases.full(src)
            assert answer == ("ok", ("z",))
            yield src.encode(), answer if not legacy or count == last else "limit"
        break
    else:
        raise AssertionError("no crossing")
    for args, answer in path.bounds():
        if answer != path.flow.LIMIT:
            raw = args[0].encode()
            assert len(raw) <= refs.LIMIT
            yield raw, answer


def extended(legacy=False):
    import index_cases as index
    # Label by construction. The old suffix pass reaches its visit cap on
    # the long chains and two largest joins, not on the smaller controls.
    for count in index.lengths()[-2:]:
        raw = chain(count).encode()
        assert len(raw) <= refs.LIMIT
        yield raw, "limit" if legacy else ("ok", ("z",))
    raw = raw.ljust(refs.LIMIT)
    yield raw, "limit" if legacy else ("ok", ("z",))
    yield raw + b" ", "size"
    for text, n, rows, out, cost, answer in index.pressure():
        assert len(text.encode()) <= refs.LIMIT
        # The first use after each leaf precedes 'copies' reads and return.
        # All k leaves reach that first use, then inspect the same suffix.
        assert cost == out * (rows - 2 * out - 2)
        yield text.encode(), "limit" if legacy and cost + out > 16 * n else answer


def mixed():
    import span_cases
    for _, text, answer in span_cases.mixed():
        yield text.encode(), answer


def pairs(before=False):
    import unit_cases
    for group, text, answer in unit_cases.paired():
        if group == "references":
            answer = unit_cases.full(text)
        elif before:
            answer = None
        else:
            assert answer == unit_cases.full(text)
        yield text.encode(), answer


def transfers(smoke):
    import unit_check
    for text, _, _, _, answer in unit_check.shapes():
        assert len(text.encode()) <= refs.LIMIT
        yield text.encode(), answer
    for group, text, answer in unit_check.cases.extra():
        if group == "extra":
            yield text.encode(), answer
    yield b"fn nothing(){return}", "profile"
    yield b"fn f(a:&mut Array<bool>){let b=a\nreturn b}", "profile"
    if not smoke:
        for _, text, answer in unit_check.cases.matrix():
            if answer is not None:
                assert unit_check.cases.full(text) == answer
            yield text.encode(), answer


def capacity(root, code):
    (root / "lexer.c").write_bytes(code)
    _, text, answer = next(
        row for row in path.cases.frozen() if row[2] and row[2][0] == "E_BORROW"
    )
    check_capacity(root, text.encode(), answer)
    check_capacity(root, *next(calls.frozen()))
    check_capacity(root, *next(records.prepared(records.cases.directed())))


def check_capacity(root, raw, answer):
    size = len(refs.wire(answer)[1])
    target = root / "capacity"
    for room in (0, size - 1, size):
        sp.run(
            [
                "gcc",
                *v.FLAGS,
                f"-DREF_OUTPUT={room}",
                "-I",
                root,
                v.HERE / "path_driver.c",
                "-o",
                target,
            ],
            check=True,
        )
        refs.verify(target, raw, answer if room == size else "output")
    print("output limits", 0, size - 1, size, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--baseline", nargs=2, type=Path)
    mode.add_argument("--tools", nargs=2, type=Path)
    mode.add_argument("--legacy", nargs=2, type=Path)
    mode.add_argument("--before-unit", nargs=2, type=Path)
    mode.add_argument("--kits", nargs=2, type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.baseline:
            tools = [p.resolve(strict=True) for p in args.baseline]
            refs.replay(
                tools, ((s.encode(), None) for _, s, _ in path.cases.expected())
            )
            return
        if args.before_unit:
            refs.replay([p.resolve(strict=True) for p in args.before_unit], pairs(True))
            return
        if args.legacy:
            tools = [p.resolve(strict=True) for p in args.legacy]
            refs.replay(tools, limits(True))
            refs.replay(tools, extended(True))
            return
        if args.smoke:
            tools = list(
                names_check.build(root, True, False, program, "path_driver.c").values()
            )
            rows = list(path.cases.frozen())
        else:
            if args.tools:
                tools = [p.resolve(strict=True) for p in args.tools]
            else:
                code = flow_kit.emit(args.kits, program().encode())
                print("C", len(code), sha256(code).hexdigest(), flush=True)
                capacity(root, code)
                tools = list(flow_kit.build(root, code, "path_driver.c", True).values())
            rows = path.cases.expected()
        refs.replay(tools, ((s.encode(), answer) for _, s, answer in rows))
        refs.replay(tools, limits())
        refs.replay(tools, extended())
        refs.replay(tools, pairs())
        refs.replay(tools, calls.frozen())
        refs.replay(tools, calls.boundaries())
        refs.replay(tools, records.prepared(records.cases.directed()))
        refs.replay(tools, transfers(args.smoke))
        if not args.smoke:
            refs.replay(tools, calls.matrix())
            calls.io_checks(tools)
            refs.replay(tools, records.prepared(records.cases.matrix()))
            refs.replay(tools, records.boundaries())
            records.io_checks(tools)
            refs.replay(tools, mixed())
            refs.replay(tools, previous())
            refs.replay(tools, refs.special())
            refs.replay(tools, loans.boundary())
            refs.io_checks(tools)


if __name__ == "__main__":
    main()
