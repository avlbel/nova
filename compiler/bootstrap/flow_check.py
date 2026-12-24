"""Cross-check branch decisions, refusing any partial or unordered source list."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import islice
from pathlib import Path
import struct
import subprocess as sp
import tempfile

import flow_cases as cases
import names_check
import precedence_check as prior

HEADER = struct.Struct("<5Q")
HERE = Path(__file__).parent
LIMIT = ("limit",)
BATCH = 256


def program():
    return prior.program() + (HERE / "flow.nova").read_text()


def execute(runners, batch, request=HEADER):
    data = bytearray()
    for text, *limits in batch:
        raw = text.encode()
        data.extend(request.pack(len(raw), *limits))
        data.extend(raw)
    result = None
    for name, tool in runners.items():
        p = sp.run([tool], input=data, capture_output=True, timeout=90)
        assert not p.returncode and not p.stderr, (name, p.returncode, p.stderr[:800])
        if result is None:
            result = p.stdout
        else:
            assert p.stdout == result, (name, "different flow protocol")
    return data, result


def decode(raw, *, moves=False, loans=False, unit=False):
    offset = 0
    while offset < len(raw):
        kind, at, want, got, n = HEADER.unpack_from(raw, offset)
        offset += HEADER.size
        assert n <= (len(raw) - offset) // 8
        sources = struct.unpack_from(f"<{n}Q", raw, offset)
        offset += n * 8
        expected = (kind == 1 and not unit) or (moves and kind == 12) or (loans and kind == 13)
        assert bool(sources) == expected
        if kind in (0, 1, 9, 10, 11):
            assert (at, want, got) == (0, 0, 0)
        yield (kind, at, want, got), sources


def reply(text, row):
    (kind, at, want, got), sources = row
    if kind in (0, 10, 11):
        return None
    if kind == 9:
        return LIMIT
    if 2 <= kind <= 5:
        return cases.straight.reply(text, row[0])
    items = prior.bind.v.Parser(text).items
    if kind == 1:
        # Declaration order is a native invariant. Sort only the public strings.
        assert tuple(sorted(set(sources))) == sources
        words = [word for word, _ in items]
        start = words.index("{")
        assert all(i + 1 < start and words[i + 1] == ":" for i in sources)
        return "ok", tuple(sorted(words[i] for i in sources))
    word, pos = items[at]
    if kind == 6:
        assert (want, got) == (2, 1)
        return "E_TYPE", pos, "expected bool, got i32", ()
    assert want == got == 0
    if kind == 7:
        return "E_TYPE", pos, "unreachable statement", ()
    assert kind == 8 and word == "fn"
    return "E_TYPE", pos, "missing return", ()


def bounds():
    for depth in (1, 2, 63, 512, 4096):
        head = "fn f(z:&i32,a:&i32)->&i32{"
        for other in ("", "else{return a}"):
            # Independent of the Python parser's recursive block limit.
            text = head + "if false{" * depth + "return z" + ("}" + other) * depth + "}"
            answer = (
                ("ok", ("a", "z")) if other else ("E_TYPE", "1:1", "missing return", ())
            )
            size = len(cases.straight.tokens(text))
            yield (text, size, size, depth, 2), answer
            yield (text, size, size, depth - 1, 2), LIMIT
            yield (text, size, size, depth, 1), LIMIT
    # Sibling branches never need more than one live frame.
    text = "fn f(a:&bool)->&bool{" + "if true{}else{}\n" * 4096 + "return a}"
    size = len(cases.straight.tokens(text))
    yield (text, size, size, 1, 1), ("ok", ("a",))
    yield (text, size, size, 0, 1), LIMIT
    text = "fn f()->&i32{}"
    size = len(cases.straight.tokens(text))
    yield (text, size, size, 0, 0), ("E_TYPE", "1:1", "missing return", ())


def requests(directed):
    for group, text, answer in directed:
        size = len(cases.straight.tokens(text))
        yield (text, size, size, size, size), answer
        if answer is not None:
            yield (text, size - 1, size, size, size), LIMIT
    yield from bounds()


def check(runners, directed):
    counts = Counter()
    digest = sha256()
    todo = iter(requests(directed))
    while block := list(islice(todo, BATCH)):
        batch, answers = zip(*block, strict=True)
        data, raw = execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row, answer in zip(batch, decode(raw), answers, strict=True):
            text = args[0]
            prediction = reply(text, row)
            if answer is None:
                assert row[0][0] == 0, (text, row)
            assert prediction == answer, (text[:160], args[1:], row, prediction, answer)
            counts[row[0][0]] += 1
    print("requests", sum(counts.values()), dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    labeled = cases.expected()
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), args.smoke, args.sanitize, program, "flow_probe.c"
        )
        print("sanitize", args.sanitize, *runners, flush=True)
        check(runners, labeled)
