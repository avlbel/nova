"""Inputs for the two branch observers. Keep independent labels for large inputs."""

from itertools import product
import random

import path_check as path
import refs_paths as cli

flow = path.flow
cases = path.cases
LIMIT = flow.LIMIT
tokens = cases.loans.base.flow.straight.tokens


def converging(k, copies):
    # All arms consume v, then a later alias is created and read repeatedly.
    # No read of r. Every transfer reaches the first use at 'late'.
    assert k and not (k & (k - 1))
    body = "let b=v"
    while k > 1:
        body = "if false{\n" + body + "\n}else{\n" + body + "\n}"
        k //= 2
    lines = ["fn f(z:&i32)->&i32{", "let v=Array<i32>()", "let r=&v[0]", *body.splitlines()]
    sites = [f"{i}:7" for i, line in enumerate(lines, 1) if line == "let b=v"]
    answer = cases.loans.base.moved("v", f"{len(lines) + 1}:11", *sites)
    lines += ["let late=&v[0]", *(f"let c{i}=late" for i in range(copies)), "return z}"]
    return "\n".join(lines), answer


def lengths():
    limit = cli.refs.LIMIT
    lo, hi = 1, limit // 8
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if len(cli.chain(mid)) <= limit:
            lo = mid
        else:
            hi = mid
    assert len(cli.chain(lo)) <= limit < len(cli.chain(hi))
    return (1, 167, 168, 169, 1024, lo)


def pressure():
    for k, copies in ((2, 0), (16, 8), (256, 512), (1024, 1024)):
        text, answer = converging(k, copies)
        n = len(tokens(text))
        cost = k * (copies + 1)
        if k <= 16:
            assert cases.full(text) == answer
        yield text, n, 2 * k + 3 + copies, k, cost, answer


def bounds():
    for call, answer in path.bounds():
        text, n, space, rows, output, visits = call
        # The common move costs a single visit from each leaf.
        if "let t=v" in text:
            k = text.count("let b=v")
            visits -= k
        yield (text, n, space, rows, output, visits), answer
    for length in lengths():
        text = cli.chain(length)
        n = len(tokens(text))
        answer = ("ok", ("z",))
        if length <= 169:
            assert cases.full(text) == answer
        call = (text, n, n, length + 4, 1, 0)
        yield call, answer
        for idx in (1, 3, 4):
            short = list(call)
            short[idx] -= 1
            yield tuple(short), LIMIT
    for text, n, rows, out, cost, answer in pressure():
        yield (text, n, n, rows, out, cost), answer
        for visits in (0, cost - 1, 16 * n):
            yield (text, n, n, rows, out, visits), answer if visits >= cost else LIMIT
        yield (text, n, n, rows, out - 1, cost), LIMIT


def combinations():
    # m is a new owner. d and e refer to it, r and q to v.
    start = cases.HEAD + "let r=&v[0]\nlet q=r\nlet m=v\nlet d=&m[0]\nlet e=d\n"
    arms = (
        "", "let x=m", "let x=m\nreturn a", "let x=d", "let x=e", "let x=q",
        "let x=m\nlet y=&m[0]", "if flag{let x=m}else{let x=v}", "return z",
        "let x=m\nif flag{let y=e}else{let y=d}", "let x=w\nlet y=m",
    )
    tails = (
        "return z", "let t=m\nreturn z", "return d", "return e", "return r",
        "let t=e\nlet y=d\nreturn z", "let y=w\nlet x=m\nreturn z",
        "if flag{return z\nlet x=d}\nreturn d", "m.push(true)\nreturn a",
    )
    for left, right, tail in product(arms, arms, tails):
        text = start + "if flag{" + left + "}else{" + right + "}\n" + tail + "}"
        yield "owners", text, cases.full(text)


def histories(count, seed):
    rng = random.Random(seed)
    choose = rng.choice
    seen = set()
    for _ in range(count):
        forks = 6

        def tree(depth):
            nonlocal forks
            seq = []
            for _ in range(rng.randrange(1, 5)):
                if depth and forks and rng.randrange(3) == 0:
                    forks -= 1
                    seq.append((tree(depth - 1), tree(depth - 1)))
                else:
                    seq.append(choose("MMNNRQQTRTZZAXY"))
            return seq

        branch = [(tree(2), tree(1)), *tree(1)]
        text, answer = cases.label(branch, choose(("true", "flag", "false")), choose(("bool", "i32")))
        if text not in seen:
            seen.add(text)
            yield "traces", text, answer
