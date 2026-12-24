"""Repeatable branch edits. Only defined forecasts count as predictions."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import re
import tempfile

import flow_cases as cases
import flow_check as flow
import names_check

SEED = 2521


def edits(count):
    rng = random.Random(SEED)
    choose = rng.choice
    base = [text for _, text, _ in (*cases.matrix(), *cases.nest())]
    words = "if else return let flag a z x y true false 1 &i32 n mut".split()
    keys = "azxyn"
    for i in range(count):
        raw = choose(base)
        mode = i % 5
        if mode == 0:
            # Mostly alpha-renaming, including collisions.
            mapping = {k: choose("abcZ_") + str(rng.randrange(16)) for k in keys}
            yield re.sub(r"\b[azxyn]\b", lambda m: mapping[m[0]], raw)
        elif mode == 1:
            token = choose(list(re.finditer(r"\b\w+\b", raw)))
            yield raw[: token.start()] + choose(words) + raw[token.end() :]
        elif mode == 2:
            index = rng.randrange(len(raw))
            insert = choose(
                ("", "\n", "//", " ", "(", ")", "🙂", "&", "0", "{", "}", "mut ")
            )
            yield raw[:index] + insert + raw[index + rng.randrange(3) :]
        elif mode == 3:
            lines = raw.splitlines()
            start = rng.randrange(1, len(lines))
            stop = rng.randrange(start, min(start + 4, len(lines)) + 1)
            part = lines[start:stop]
            if rng.randrange(2):
                del lines[start:stop]
            at = rng.randrange(1, len(lines) + 1)
            yield "\n".join(lines[:at] + part + lines[at:])
        else:
            # Structured changes with both local and parameter roots.
            ty = choose(("i32", "bool"))
            arg = choose(("i32", "bool"))
            test = choose(("flag", "true", "false", "q", "1", "&flag"))
            a = choose(("p", "r", "&v[0]", "&flag", "&b[0]"))
            b = choose(("p", "&v[1]", "&flag", "&b[1]"))
            alias = choose(("p", "&v[0]", "&b[0]"))
            push = choose(("", "v.push(1)", "v.push(true)", "v.pop()"))
            decl = choose(("let", "var"))
            tail = choose(("", "return p", "return r", "return &b[0]"))
            yes = choose((f"return {a}", f"{push}\nreturn {a}", push))
            no = choose((f"return {b}", push, ""))
            yield (
                f"fn f(p:&{arg},b:&Array<{ty}>,flag:bool)->&{ty}{{\n"
                f"{decl} v=Array<{arg}>()\nlet r={alias}\n"
                f"if {test}{{{yes}}}else{{{no}}}\n{tail}}}"
            )


def audit(runners, count):
    seen = set()
    counts = Counter()
    digest = sha256()
    batch = []

    def flush():
        data, raw = flow.execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row in zip(batch, flow.decode(raw), strict=True):
            text = args[0]
            tag = row[0][0]
            counts[tag] += 1
            if tag in (0, 10, 11):
                continue
            assert tag != 9, (text, row)
            actual = cases.straight.full(text)
            answer = flow.reply(text, row)
            assert actual == answer, (text, row, answer, actual)
        batch.clear()

    for text in edits(count):
        if text in seen:
            continue
        seen.add(text)
        size = len(text.encode()) + 2
        batch.append((text, size, size, size, size))
        if len(batch) == flow.BATCH:
            flush()
    if batch:
        flush()
    assert sum(counts.values()) == len(seen)
    print(
        "seed",
        SEED,
        "draws",
        count,
        "unique",
        len(seen),
        "predicted",
        sum(counts[k] for k in range(1, 9)),
    )
    print("status", dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--count", type=int, default=100000)
    args = opt.parse_args()
    if args.count < 1:
        opt.error("positive count required")
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), False, args.sanitize, flow.program, "flow_probe.c"
        )
        print("sanitize", args.sanitize, *runners, flush=True)
        audit(runners, args.count)
