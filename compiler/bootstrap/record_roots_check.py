"""Verify record selections, including exact parameter slots and first exits."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import random
import re
import tempfile

import flow_check as flow
import flow_kit
import names_check
import record_roots_cases as cases
import substitute_check as sub
from verify import Parser


def program():
    return flow.program() + (flow.HERE / "record_roots.nova").read_text()


def decode(text, row):
    if row[0][0] in (7, 8):
        return flow.reply(text, row)
    assert row[0][0] in (0, 1, 9, 10, 11)
    return sub.decode(text, row)


def bounds(runners, smoke):
    tests = []
    for depth in (0, 1, 64, 128 if smoke else 4096):
        lines = ["struct T{z:bool}", "fn f(z:&T,a:&T)->&T{"]
        lines.extend(["if true{"] * depth)
        lines.append("return z")
        lines.extend(["}else{return a}"] * depth)
        text = "\n".join(lines) + "}"
        words = [w for w, _ in Parser(text).items]
        z = words.index("z", words.index("fn"))
        a = words.index("a", z)
        expected = (z, a) if depth else (z,)
        if depth <= 64:
            assert sub.oracle(text, expected) == ("ok", ("a", "z") if depth else ("z",))
        n = len(words)
        tests.append(((text, n, n, 0, 2), ((1, 0, 0, 0), expected)))
        for limit, space, room, status in ((n-1,n,2,9), (n,0,2,11), (n,n,1,9)):
            tests.append(((text, limit, space, 0, room), ((status, 0, 0, 0), ())))
    batch, expected = zip(*tests, strict=True)
    data, raw = flow.execute(runners, batch)
    assert tuple(flow.decode(raw)) == expected
    print("bounds", len(tests), sha256(data + raw).hexdigest(), flush=True)


def edits():
    rng = random.Random(2691)
    choose = rng.choice
    bases = [s for rows in (cases.directed, cases.matrix) for s, _ in rows()]
    seen = set()
    for i in range(30000):
        text = choose(bases)
        if i % 3 == 0:
            at = rng.randrange(len(text))
            part = choose((" ", "", "\n", "//", "mut ", "&", "🙂", "{", "}", ","))
            text = text[:at] + part + text[at+rng.randrange(3):]
        elif i % 3 == 1:
            words = list(re.finditer(r"\b\w+\b", text))
            word = choose(words)
            part = choose(("let", "var", "return", "true", "1", choose(words)[0],
                           "usize", "id", "bool", "OtherFlag", "entity", "missing"))
            text = text[:word.start()] + part + text[word.end():]
        else:
            mapping = {k: choose(("T", "f", "v", "a", "Z")) + str(rng.randrange(11))
                       for k in ("z", "a", "T", "Bucket", "Data_4", "OtherFlag", "flag", "copy")}
            text = re.sub(r"\b\w+\b", lambda m: mapping.get(m[0], m[0]), text)
        if text not in seen:
            seen.add(text)
            yield sub.request(text), None


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        probe = "record_roots_probe.c"
        if args.kits:
            code = flow_kit.emit(args.kits, program().encode())
            print("c", len(code), sha256(code).hexdigest())
            runners = flow_kit.build(root, code, probe, args.sanitize)
        else:
            runners = names_check.build(root, args.smoke, args.sanitize, program, probe)
        print("sanitize", args.sanitize, *runners, flush=True)
        for fn in (cases.directed, cases.matrix):
            sub.check(runners, fn.__name__, ((sub.request(s), a) for s, a in fn()), decode)
        sub.check(runners, "outside", ((sub.request(s), None) for s in cases.excluded()), decode)
        bounds(runners, args.smoke)
        if not args.smoke:
            sub.check(runners, "edits", edits(), decode)


if __name__ == "__main__":
    main()
