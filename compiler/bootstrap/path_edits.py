"""Differential replay outside the directed shapes, including invalid edits."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import re
import tempfile

import path_check as check

SEED = 2581


def edits(count):
    rng = random.Random(SEED)
    choose = rng.choice
    bases = [
        s
        for _, s, _ in (
            *check.cases.matrix(),
            *check.cases.extra(),
            *check.cases.frozen(),
        )
    ]
    ids = ("a", "z", "r", "q", "t", "flag", "b", "v", "w", "missing")
    for step in range(count):
        raw = choose(bases)
        mode = step % 7
        lines = raw.splitlines()
        i = rng.randrange(1, len(lines))
        if mode == 0:
            mapping = {k: choose(ids) + str(rng.randrange(12)) for k in ids}
            yield re.sub(r"\b\w+\b", lambda m: mapping.get(m[0], m[0]), raw)
        elif mode == 1:
            t = choose(list(re.finditer(r"\b\w+\b", raw)))
            yield (
                raw[: t.start()]
                + choose((*ids, "let", "var", "true", "&v[0]", "return", "if"))
                + raw[t.end() :]
            )
        elif mode == 2:
            index = rng.randrange(len(raw))
            insert = choose(
                ("", "\n", "//", " ", "(", ")", "🙂", "&", "0", "{", "}", "mut ")
            )
            yield raw[:index] + insert + raw[index + rng.randrange(3) :]
        elif mode == 3:
            j = rng.randrange(1, len(lines))
            lines[i], lines[j] = lines[j], lines[i]
            yield "\n".join(lines)
        elif mode == 4:
            name = choose(ids)
            lines.insert(
                i,
                choose(
                    (
                        f"let copy={name}",
                        f"return {name}",
                        f"let addr=&{name}[1]",
                        f"{name}.push(true)",
                        f"var b={name}",
                        f"let c=({name})",
                        f"if false{{let b={name}}}",
                        choose(lines[1:]),
                    )
                ),
            )
            yield "\n".join(lines)
        else:

            def block(depth):
                body = []
                for k in range(rng.randrange(1, 4)):
                    if depth and rng.randrange(4) == 0:
                        cond = choose(("flag", "true", "false", "1"))
                        body.append(
                            f"if {cond}{{{block(depth - 1)}}}else{{{block(depth - 1)}}}"
                        )
                    else:
                        x = choose(("v", "w", "b", "v"))
                        y = choose(("r", "s", "q", "t", "z"))
                        body.append(
                            choose(
                                (
                                    f"let b={x}",
                                    f"var c={x}",
                                    f"let s=&{x}[0]",
                                    f"let d{k}={y}",
                                    f"return {y}",
                                    f"return &{x}[0]",
                                    f"{x}.push(true)",
                                    f"{x}.push(1)",
                                    "return a",
                                    "return z",
                                )
                            )
                        )
                return "\n".join(body)

            head = check.cases.HEAD.replace("let v=", choose(("let v=", "var v=")))
            prefix = head + "let r=&v[0]\nlet q=r\nlet t=&w[1]\n"
            suffix = choose(("", "return r", "return z", "let m=w\nreturn t"))
            yield (
                prefix
                + "if flag{"
                + block(3)
                + "}else{"
                + block(2)
                + "}\n"
                + suffix
                + "}"
            )


def audit(runners, count, execute=check.execute):
    seen = set()
    counts = Counter()
    sites = Counter()
    digest = sha256()
    batch = []

    def flush():
        data, raw = execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, row in zip(batch, check.decode(raw), strict=True):
            text = args[0]
            tag = row[0][0]
            counts[tag] += 1
            if tag in (0, 10, 11):
                continue
            assert tag != 9, (text, row)
            actual = check.cases.full(text)
            answer = check.reply(text, row)
            assert actual == answer, (text, row, answer, actual)
            if tag == 13:
                sites[answer[3][0]["role"]] += 1
        batch.clear()

    for text in edits(count):
        if text in seen:
            continue
        seen.add(text)
        size = len(text.encode()) + 2
        batch.append((text, size, size, size, size, 16 * size))
        if len(batch) == check.flow.BATCH:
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
        sum(v for k, v in counts.items() if k not in (0, 10, 11)),
    )
    print(
        "status", dict(sorted(counts.items())), "origins", dict(sorted(sites.items()))
    )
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
        runners = check.build(work, args)
        print("sanitize", args.sanitize, *runners, flush=True)
        audit(runners, args.count)
