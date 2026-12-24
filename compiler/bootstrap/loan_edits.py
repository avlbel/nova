"""Differential replay. Charge every abstention separately from a diagnosis."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import re
import subprocess as sp

import loan_cases as cases
import refs_check as refs

SEED = 2571
COUNT = 8000


def edits():
    source = [s for _, s, _ in cases.matrix()]
    rng = random.Random(SEED)
    choose = rng.choice
    ids = ("r", "v", "s", "w", "z", "t", "bv", "bw", "c0", "c1", "extra")
    for step in range(COUNT):
        text = choose(source)
        mode = step % 5
        if mode == 0:
            names = {name: choose(ids) + str(rng.randrange(30)) for name in ids}
            yield re.sub(r"\b\w+\b", lambda m: names.get(m[0], m[0]), text)
        elif mode == 1:
            token = choose(list(re.finditer(r"\b\w+\b", text)))
            replacement = choose((*ids, "var", "let", "_", "true", "&v[0]", "return"))
            yield text[: token.start()] + replacement + text[token.end() :]
        else:
            body = text[:-1].splitlines()
            at = rng.randrange(1, len(body))
            if mode == 2:
                other = rng.randrange(1, len(body))
                body[at], body[other] = body[other], body[at]
            elif mode == 3:
                name = choose(ids)
                body.insert(
                    at,
                    choose(
                        (
                            f"let copy={name}",
                            f"return {name}",
                            f"let addr=&{name}[1]",
                            f"{name}.push(true)",
                            f"var b={name}",
                            f"let c=({name})",
                            f"if false{{let b={name}}}",
                            choose(body[1:]),
                        )
                    ),
                )
            else:
                body[at] = choose(("// 🙂\n", " ", "\t", "  // so far\n  ")) + body[at]
                body[1] = body[1].replace("let", "var")
            yield "\n".join(body) + "}"


def run(tools):
    counts = Counter()
    digest = sha256()
    seen = set()
    for text in edits():
        if text in seen:
            continue
        seen.add(text)
        raw = text.encode()
        reference = None
        for tool in tools:
            p = sp.run([tool], input=raw, timeout=15, capture_output=True)
            data = (p.returncode, p.stdout)
            assert not p.stderr and (reference is None or reference == data), (
                tool,
                text,
                data,
            )
            reference = data
        if reference[0] == 2:
            why = next(
                (r for r in ("profile", "parse", "bind") if refs.wire(r) == reference),
                None,
            )
            assert why, (text, reference)
            counts[why] += 1
        else:
            answer = cases.base.flow.straight.full(text)
            assert refs.wire(answer) == reference, (text, answer, reference)
            counts[answer[0]] += 1
        digest.update(len(raw).to_bytes(8, "little"))
        digest.update(raw)
        digest.update(reference[1])
    print(
        "edits",
        SEED,
        COUNT,
        len(seen),
        dict(sorted(counts.items())),
        digest.hexdigest(),
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("tools", nargs=2, type=Path)
    run([p.resolve(strict=True) for p in opt.parse_args().tools])
