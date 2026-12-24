"""Cross-check continuation analysis without consulting the generated C for labels."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import islice
from pathlib import Path
import struct
import tempfile

import flow_kit
import move_check as move
import names_check
import path_cases as cases

flow = move.flow
REQUEST = struct.Struct("<6Q")


def program():
    return move.program() + (flow.HERE / "paths.nova").read_text()


def execute(runners, batch):
    return flow.execute(runners, batch, REQUEST)


def decode(raw):
    return flow.decode(raw, moves=True, loans=True)


def reply(text, row):
    (kind, at, name, use), payload = row
    if kind != 13:
        return move.reply(text, row)
    (init,) = payload
    items = flow.prior.bind.v.Parser(text).items
    assert 0 < name < init < at < use < len(items)
    assert items[name][0] == items[use][0]
    return cases.loans.conflict(
        items[at][1],
        items[name][0],
        items[init][0] == "&",
        items[init][1],
        items[use][1],
    )


def bounds():
    for depth in (1, 2, 64, 4096):
        lines = [
            "fn f(z:&i32)->&i32{",
            "let v=Array<i32>()",
            "let r=&v[0]",
            *(["if false{"] * depth),
            "let b=v",
            *(["}else{}"] * depth),
            "return r}",
        ]
        text = "\n".join(lines)
        n = len(cases.loans.base.flow.straight.tokens(text))
        call = (text, n, n, depth + 4, 1, 1)
        yield (
            call,
            cases.loans.conflict(
                f"{depth + 4}:7", "r", True, "3:7", f"{2 * depth + 5}:8"
            ),
        )
        for idx in (1, 3, 4, 5):
            short = list(call)
            short[idx] -= 1
            yield tuple(short), flow.LIMIT

    for depth in (1, 2, 6, 10):
        body = "let b=v"
        for _ in range(depth):
            body = "if false{\n" + body + "\n}else{\n" + body + "\n}"
        lines = [
            "fn f(z:&i32)->&i32{",
            "let v=Array<i32>()",
            "let r=&v[0]",
            *body.splitlines(),
            "let t=v",
            "return z}",
        ]
        text = "\n".join(lines)
        n = len(cases.loans.base.flow.straight.tokens(text))
        sites = [f"{i}:7" for i, s in enumerate(lines, 1) if s == "let b=v"]
        k = len(sites)
        assert k == 1 << depth
        call = (text, n, n, 2 * k + 3, k, 2 * k)
        yield call, cases.loans.base.moved("v", f"{len(lines) - 1}:7", *sites)
        for idx in (1, 3, 4, 5):
            short = list(call)
            short[idx] -= 1
            yield tuple(short), flow.LIMIT


def requests(directed):
    for group, text, answer in directed:
        size = len(cases.loans.base.flow.straight.tokens(text))
        args = (text, size, size, size, size, 16 * size)
        yield args, answer
        if answer:
            yield (text, size - 1, *args[2:]), flow.LIMIT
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
        for args, row, answer in zip(batch, decode(raw), answers, strict=True):
            text = args[0]
            prediction = reply(text, row)
            if answer is None:
                assert row[0][0] == 0, (text, row)
            assert prediction == answer, (text[:300], args[1:], row, prediction, answer)
            counts[row[0][0]] += 1
    print("requests", sum(counts.values()), dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


def build(work, args):
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("c", len(code), sha256(code).hexdigest(), flush=True)
        return flow_kit.build(Path(work), code, "path_probe.c", args.sanitize)
    return names_check.build(
        Path(work), args.smoke, args.sanitize, program, "path_probe.c"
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
