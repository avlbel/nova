"""Differential replay for local owner transfers with nested branches."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import re
import tempfile

import move_check as move
import move_cases as cases

SEED = 2531


def edits(count):
    rng = random.Random(SEED)
    choose = rng.choice
    base = [text for _, text, _ in (*cases.matrix(), *cases.nested(), *cases.special())]
    words = ("a", "z", "flag", "v", "b", "q", "r", "w", "t", "missing")
    for step in range(count):
        raw = choose(base)
        mode = step % 5
        if mode == 0:
            mapping = {k: choose(words) + str(rng.randrange(20)) for k in words}
            yield re.sub(r"\b\w+\b", lambda m: mapping.get(m[0], m[0]), raw)
        elif mode == 1:
            t = choose(list(re.finditer(r"\b\w+\b", raw)))
            yield (
                raw[: t.start()]
                + choose((*words, "var", "let", "true", "&v[0]", "return"))
                + raw[t.end() :]
            )
        elif mode == 2:
            index = rng.randrange(len(raw))
            insert = choose(
                ("", "\n", "//", " ", "(", ")", "🙂", "&", "0", "{", "}", "mut ")
            )
            yield raw[:index] + insert + raw[index + rng.randrange(3) :]
        elif mode == 3:
            lines = raw.splitlines()
            start = rng.randrange(1, len(lines))
            name = choose(("b", "w", "v", "a", "flag"))
            insert = choose(
                (
                    f"let r={name}",
                    f"let q=&{name}[0]",
                    f"return &{name}[0]",
                    f"return {name}",
                    f"{name}.push(true)",
                    f"var w={name}",
                    f"if flag{{let r={name}}}else{{return z}}",
                    choose(lines),
                )
            )
            lines.insert(start, insert)
            yield "\n".join(lines)
        else:

            def block(depth):
                body = []
                for i in range(rng.randrange(1, 4)):
                    if depth and rng.randrange(3) == 0:
                        cond = choose(("true", "false", "flag", "1"))
                        body.append(
                            f"if {cond}{{{block(depth - 1)}}}else{{{block(depth - 1)}}}"
                        )
                    else:
                        name = choose(("v", "w", "q", "v"))
                        body.append(
                            choose(
                                (
                                    f"let b={name}",
                                    f"let q={name}",
                                    f"var r={name}",
                                    f"{name}.push(1)",
                                    f"{name}.push(false)",
                                    "return a",
                                    "return z",
                                    f"return &{name}[0]",
                                )
                            )
                        )
                return "\n".join(body)

            yield (
                "fn f(a:&i32,z:&bool,flag:bool)->&i32{\nvar v=Array<i32>()\n"
                "let w=Array<bool>()\n" + block(3) + "\nreturn a}"
            )


def audit(runners, count):
    seen = set()
    counts = Counter()
    sites = Counter()
    digest = sha256()
    batch = []

    def flush():
        data, raw = move.execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row in zip(batch, move.flow.decode(raw, moves=True), strict=True):
            text = args[0]
            tag = row[0][0]
            counts[tag] += 1
            if tag in (0, 10, 11):
                continue
            assert tag != 9, (text, row)
            actual = cases.flow.straight.full(text)
            answer = move.reply(text, row)
            assert actual == answer, (text, row, answer, actual)
            if tag == 12:
                sites[len(row[1])] += 1
        batch.clear()

    for text in edits(count):
        if text in seen:
            continue
        seen.add(text)
        size = len(text.encode()) + 2
        batch.append((text, size, size, size, size, size, 16 * size))
        if len(batch) == move.flow.BATCH:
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
        sum(counts[k] for k in range(1, 9)) + counts[12],
    )
    print("status", dict(sorted(counts.items())), "sites", dict(sorted(sites.items())))
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--count", type=int, default=100000)
    opt.add_argument("--kits", nargs=2, type=Path)
    opt.set_defaults(smoke=False)
    args = opt.parse_args()
    if args.count < 1:
        opt.error("positive count required")
    with tempfile.TemporaryDirectory() as work:
        runners = move.build(work, args)
        print("sanitize", args.sanitize, *runners, flush=True)
        audit(runners, args.count)
