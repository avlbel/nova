"""Check the first transfer error, including the complete ordered witness."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import islice
from pathlib import Path
import struct
import tempfile

import flow_check as flow
import flow_kit
import move_cases as cases
import names_check

REQUEST = struct.Struct("<7Q")


def program():
    return flow.program() + (flow.HERE / "moves.nova").read_text()


def execute(runners, batch):
    return flow.execute(runners, batch, REQUEST)


def reply(text, row):
    (kind, at, want, got), payload = row
    if kind != 12:
        return flow.reply(text, row)
    assert want == got == 0
    assert tuple(sorted(set(payload))) == payload and payload[-1] < at
    items = flow.prior.bind.v.Parser(text).items
    name, pos = items[at]
    assert all(items[i][0] == name for i in payload)
    return cases.moved(name, pos, *(items[i][1] for i in payload))


def bounds():
    for args, answer in flow.bounds():
        yield (*args, 0, 0), answer
    for depth in (1, 2, 64, 4096):
        # One transfer in nested first arms. It is suspended and restored
        # at every level. The exact work budget is twice the depth.
        text = (
            "fn f(a:&i32)->&i32{\nlet v=Array<i32>()\n"
            + "if false{" * depth
            + "\nlet b=v\n"
            + "}" * depth
            + "\nlet t=v\nreturn a}"
        )
        size = len(cases.flow.straight.tokens(text))
        call = (text, size, size, depth, 1, 1, 2 * depth)
        yield call, cases.moved("v", "6:7", "4:7")
        for idx in (3, 4, 5, 6):
            short = list(call)
            short[idx] -= 1
            yield tuple(short), flow.LIMIT

    # As many paths as leaves, all transferring the same outer owner.
    for depth in (1, 2, 6, 10):
        body = "let b=v"
        for _ in range(depth):
            body = "if false{\n" + body + "\n}else{\n" + body + "\n}"
        lines = [
            "fn f(a:&i32)->&i32{",
            "let v=Array<i32>()",
            *body.splitlines(),
            "let t=v",
            "return a}",
        ]
        text = "\n".join(lines)
        sites = [f"{i}:7" for i, s in enumerate(lines, 1) if s == "let b=v"]
        size = len(cases.flow.straight.tokens(text))
        assert len(sites) == 1 << depth
        call = (text, size, size, depth, len(sites), len(sites), depth * len(sites))
        yield call, cases.moved("v", f"{len(lines) - 1}:7", *sites)
        for idx in (4, 5, 6):
            short = list(call)
            short[idx] -= 1
            yield tuple(short), flow.LIMIT


def requests(directed):
    for group, text, answer in directed:
        size = len(cases.flow.straight.tokens(text))
        args = (text, size, size, size, size, size, 16 * size)
        yield args, answer
        if answer is not None:
            yield (text, size - 1, *args[2:]), flow.LIMIT
        if answer and answer[0] == "E_MOVE":
            yield (*args[:4], len(answer[3]) - 1, *args[5:]), flow.LIMIT
    yield from bounds()


def check(runners, directed):
    counts = Counter()
    digest = sha256()
    todo = iter(requests(directed))
    while block := list(islice(todo, flow.BATCH)):
        batch, answers = zip(*block, strict=True)
        data, raw = execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row, answer in zip(
            batch, flow.decode(raw, moves=True), answers, strict=True
        ):
            text = args[0]
            prediction = reply(text, row)
            if answer is None:
                assert row[0][0] == 0, (text, row)
            assert prediction == answer, (text[:180], args[1:], row, prediction, answer)
            counts[row[0][0]] += 1
    print("requests", sum(counts.values()), dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


def build(work, args):
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("c", len(code), sha256(code).hexdigest(), flush=True)
        return flow_kit.build(Path(work), code, "move_probe.c", args.sanitize)
    return names_check.build(
        Path(work), args.smoke, args.sanitize, program, "move_probe.c"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    labeled = cases.expected()
    with tempfile.TemporaryDirectory() as work:
        runners = build(work, args)
        print("sanitize", args.sanitize, *runners, flush=True)
        check(runners, labeled)
