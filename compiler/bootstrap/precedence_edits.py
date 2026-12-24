"""Differential checks on edited programs. Only full predictions are claims."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import re
import tempfile

import names_check
import precedence_cases as cases
import precedence_check as check

SEED = 2491
BATCH = 256


def edits(count):
    rng = random.Random(SEED)
    choose = rng.choice
    base = [text for _, text, _ in cases.matrix()]
    names = ("name", "arg", "i", "v2", "main", "count", "abc", "bool", "x", "q")
    atoms = ("p", "a", "r", "true", "i32", "bool", "mut", "none", "Array", "missing")
    for step in range(count):
        raw = choose(base)
        if step % 5 == 0:
            # Consistent and colliding substitutions, including names with digits.
            mapping = {
                k: choose(names) + str(rng.randrange(50)) for k in ("a", "p", "r", "f")
            }
            if rng.randrange(3) == 0:
                mapping["r"] = mapping["p"]
            yield re.sub(r"\b[aprf]\b", lambda m: mapping[m[0]], raw)
        elif step % 5 == 1:
            # Mix up instructions or duplicate one, keeping a valid header.
            prefix, rest = raw.split("{", 1)
            lines = rest.strip().splitlines()
            if len(lines) > 1:
                if rng.randrange(2):
                    lines.insert(rng.randrange(len(lines)), choose(lines[:-1]))
                else:
                    rng.shuffle(lines)
            yield prefix + "{\n" + "\n".join(lines)
        elif step % 5 == 2:
            index = rng.randrange(len(raw))
            insert = choose(
                (
                    "",
                    " ",
                    "\r",
                    "\n",
                    "//",
                    " ",
                    "(",
                    ")",
                    "🙂",
                    "&",
                    "=",
                    "[]",
                    "0",
                    ".",
                    "α",
                    "mut ",
                )
            )
            yield raw[:index] + insert + raw[index + rng.randrange(3) :]
        elif step % 5 == 3:
            match = choose(list(re.finditer(r"\b\w+\b", raw)))
            yield raw[: match.start()] + choose(atoms) + raw[match.end() :]
        else:
            index = choose(("0", "false", "1", "0005", "٢", str(2**64), str(2**64 - 1)))
            ref = choose(("&a[" + index + "]", "p", "&mut a[0]", "missing", "&p"))
            decl = choose(("var", "let"))
            lead = choose(("", "a.push(true)\n", "a.push(0)\n", "if false{return p}\n"))
            post = choose(("", "a.push(false)\n", "a.push(1)\n", "a.pop()\n"))
            args = choose(("p:&i32", "p:&bool", "p:&Array<i32>", "p:&mut i32"))
            ty = choose(("bool", "i32"))
            result = choose(("bool", "i32"))
            yield f"fn f({args})->&{result}{{\n{decl} a=Array<{ty}>()\n{lead}let b={ref}\n{post}return b}}"


def audit(runners, count):
    seen = set()
    counts = Counter()
    digest = sha256()
    batch = []

    def flush():
        data, raw = check.bind.execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for (src, _, _), row in zip(
            batch, check.bind.OUT.iter_unpack(raw), strict=True
        ):
            tag = row[0]
            counts[tag] += 1
            if tag in (0, 10, 11):
                assert row[1:] == (0, 0, 0)
                continue
            assert tag in (1, 2, 3, 4, 5), (src, row)
            full = cases.full(src)
            prediction = cases.reply(src, row)
            assert prediction == full, (src, row, prediction, full)
        batch.clear()

    for src in edits(count):
        if src in seen:
            continue
        seen.add(src)
        limit = len(src.encode()) + 2
        batch.append((src, limit, limit))
        if len(batch) == BATCH:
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
        sum(counts[k] for k in range(1, 6)),
    )
    print("status", dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--count", type=int, default=50000)
    args = opt.parse_args()
    if args.count < 1:
        opt.error("positive count required")
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), False, args.sanitize, check.program, "precedence_probe.c"
        )
        print("sanitize", args.sanitize, *runners, flush=True)
        audit(runners, args.count)
