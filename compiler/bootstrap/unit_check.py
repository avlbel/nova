"""Cross-check first transfers and empty returns on the B3 tables."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
from pathlib import Path
import random
import re
import tempfile

import flow_kit
import index_check
import names_check
import unit_cases as cases

path = index_check.path
flow = path.flow
UNKNOWN = ("unknown",)


def program():
    return index_check.program() + (flow.HERE / "unit_moves.nova").read_text()


def shapes():
    for k in (1, 2, 4, 64, 1024):
        body = "let b=a"
        for _ in range(k.bit_length() - 1):
            body = "if flag{\n" + body + "\n}else{\n" + body + "\n}"
        lines = ["fn f(flag:bool,a:&mut Array<i32>){", *body.splitlines(), "let q=a}"]
        text = "\n".join(lines)
        sites = [f"{i}:7" for i, line in enumerate(lines, 1) if line == "let b=a"]
        answer = cases.moves.moved("a", f"{len(lines)}:7", *sites)
        assert k == len(sites)
        if k <= 64:
            assert cases.full(text) == answer
        yield text, 2 * k, k, k, answer
    for length in (1, 168, 8000):
        lines = ["fn f(a:&mut Array<bool>){", "let x0=a"]
        lines.extend(f"let x{i}=x{i-1}" for i in range(1, length))
        text = "\n".join(lines) + "}"
        yield text, length, 0, length, cases.OK
    for depth in (1, 64, 4096):
        lines = [
            "fn f(a:&mut Array<bool>){", *(["if true{"] * depth),
            "let x=a", "return", *(["}else{}"] * depth), "let y=a}",
        ]
        yield "\n".join(lines), depth + 3, 0, 2, cases.OK
    yield "fn f(a:&Array<i32>){let x=a\nlet y=a}", 2, 0, 0, cases.OK


def bounds():
    for text, rows, out, budget, answer in shapes():
        n = len(cases.tokens(text))
        call = (text, n, n, rows, out, budget)
        yield call, answer
        for column in (1, 3, 4, 5):
            if call[column]:
                short = list(call)
                short[column] -= 1
                yield tuple(short), flow.LIMIT


def directed(smoke):
    counts = Counter()
    matrix = cases.matrix()
    if smoke:
        matrix = islice(matrix, 120)
    inputs = chain(cases.paired(), cases.extra(), matrix, cases.histories(100 if smoke else 30000, 2641))
    for group, text, answer in inputs:
        if answer:
            actual = cases.full(text)
            assert actual == answer, (text, answer, actual)
        counts[group, answer[0] if answer else "outside"] += 1
        n = len(cases.tokens(text))
        yield (text, n, n, n, n, n), answer or UNKNOWN
    print("labeled", sum(counts.values()), "seed", 2641)
    print("outcomes", dict(sorted(counts.items())))
    yield from bounds()


def edits(draws=50000):
    rng = random.Random(2642)
    choose = rng.choice
    bases = [s for _, s, _ in chain(cases.matrix(), cases.extra(), cases.paired())]
    seen = set()
    for i in range(draws):
        text = choose(bases)
        words = re.findall(r"\b\w+\b", text)
        names = ("a", "b", "c", "flag", "n", "copy", choose(words))
        if i % 4 == 0:
            k = rng.randrange(len(text))
            char = choose((" ", "", "\n", "//", "mut ", "&", "🙂", "{", "}"))
            text = text[:k] + char + text[k+rng.randrange(3):]
        elif i % 4 == 1:
            token = choose(list(re.finditer(r"\b\w+\b", text)))
            value = choose((*names, "let", "var", "true", "return", "if", "mut"))
            text = text[:token.start()] + value + text[token.end():]
        elif i % 4 == 2:
            mapping = {k: choose(names) + str(rng.randrange(10)) for k in ("a", "b", "c", "flag")}
            text = re.sub(r"\b\w+\b", lambda m: mapping.get(m[0], m[0]), text)
        else:
            lines = text.splitlines()
            name = choose(names)
            line = choose(("return", f"let copy={name}", f"var c={name}", choose(lines)))
            lines.insert(rng.randrange(len(lines)), line)
            text = "\n".join(lines)
        if text in seen:
            continue
        seen.add(text)
        n = len(text.encode()) + 2
        yield (text, n, n, n, n, n), None
    print("edits", len(seen), "seed", 2642)


def replay(runners, rows):
    counts = Counter()
    digest = sha256()
    while block := list(islice(rows, flow.BATCH)):
        batch, answers = zip(*block, strict=True)
        data, raw = path.execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        decoded = flow.decode(raw, unit=True, moves=True)
        for args, row, answer in zip(batch, decoded, answers, strict=True):
            text = args[0]
            tag = row[0][0]
            assert tag in (0, 1, 7, 9, 10, 11, 12)
            counts[tag] += 1
            if answer is None:
                if tag in (0, 10, 11):
                    continue
                assert tag != 9
                answer = cases.full(text)
            prediction = path.move.reply(text, row)
            if answer == UNKNOWN:
                assert tag in (0, 10, 11), (text, row)
            else:
                assert prediction == answer, (text[:400], args[1:], row, prediction, answer)
    print("requests", sum(counts.values()), dict(sorted(counts.items())))
    print("sha256", digest.hexdigest(), flush=True)


def build(root, args):
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("C", len(code), sha256(code).hexdigest())
        return flow_kit.build(root, code, "unit_probe.c", args.sanitize)
    return names_check.build(root, args.smoke, args.sanitize, program, "unit_probe.c")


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
        replay(runners, directed(args.smoke))
        if not args.smoke:
            replay(runners, edits())
