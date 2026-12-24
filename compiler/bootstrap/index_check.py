"""Audit indexed transfers against suffix scans, executions and the full checker."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
from pathlib import Path
import tempfile

import flow_kit
import index_cases as cases
import names_check
import path_check as path
import path_edits
import rank_check

flow = path.flow
SEED = 2611


def program():
    return rank_check.program() + (flow.HERE / "indexed.nova").read_text()


def labeled(smoke):
    if smoke:
        yield from path.cases.frozen()
        yield from path.cases.extra()
        yield from islice(cases.combinations(), 120)
    else:
        yield from path.cases.expected()
        yield from cases.combinations()
    yield from cases.histories(100 if smoke else 30000, SEED)


def directed(smoke):
    counts = Counter()
    digest = sha256()
    for group, text, answer in labeled(smoke):
        if group == "traces":
            actual = cases.cases.full(text)
            assert actual == answer, (text, actual, answer)
        if group in ("traces", "owners"):
            digest.update(text.encode() + b"\0" + repr(answer).encode() + b"\n")
        if group == "traces" and "=v\n" not in text and "=w\n" not in text:
            # A path query requires at least one syntactic transfer.
            answer = None
        counts[group, answer[0] if answer else "outside"] += 1
        n = len(cases.tokens(text))
        call = (text, n, n, n, n, 16 * n)
        yield call, answer
        if answer:
            yield (text, n - 1, *call[2:]), flow.LIMIT
    print("labeled", sum(counts.values()), "seed", SEED, digest.hexdigest())
    print("outcomes", dict(sorted(counts.items())))


def replay(runners, todo, execute):
    digest = sha256()
    counts = Counter()
    while rows := list(islice(todo, flow.BATCH)):
        batch, answers = zip(*rows, strict=True)
        data, raw = execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row, answer in zip(batch, path.decode(raw), answers, strict=True):
            text = args[0]
            prediction = path.reply(text, row)
            if answer is None:
                assert row[0][0] == 0, (text, row)
            assert prediction == answer, (text[:300], args[1:], row, prediction, answer)
            counts[row[0][0]] += 1
    print("requests", sum(counts.values()), dict(sorted(counts.items())))
    print("sha256", digest.hexdigest(), flush=True)


def build(root, args):
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("C", len(code), sha256(code).hexdigest())
        return flow_kit.build(root, code, "index_probe.c", args.sanitize)
    return names_check.build(root, args.smoke, args.sanitize, program, "index_probe.c")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = build(Path(work), args)
        print("sanitize", args.sanitize, *runners, flush=True)
        replay(runners, chain(directed(args.smoke), cases.bounds()), path.execute)
        if not args.smoke:
            path_edits.audit(runners, 100000)
