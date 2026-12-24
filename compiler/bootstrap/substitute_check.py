"""Replay function pairs and perturbations through the bound call observer."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
from pathlib import Path
import random
import re
import tempfile

import flow_check as flow
import flow_kit
import names_check
import substitute_cases as cases
from subset import Compiler, Error
from verify import Parser


def program():
    return flow.program() + (flow.HERE / "substitute.nova").read_text()


def oracle(text, sources):
    try:
        comp = Compiler(text)
        comp.build(library=True)
    except Error as err:
        return err.code, err.pos, err.message, tuple(err.related)
    # Compiler visits the dependency before the caller in either source order.
    name = next(reversed(comp.info))
    names = tuple(comp.info[name]["returns_ref_from"])
    if sources:
        words = [w for w, _ in Parser(text).items]
        start, = (i for i, t in enumerate(words) if t == "fn" and words[i + 1] == name)
        end = words.index("{", start)
        expected = tuple(i for i in range(start + 2, end)
                         if words[i + 1] == ":" and words[i] in names)
        assert sources == expected, (text, sources, expected)
    return "ok", names


def decode(text, row):
    answer, sources = row
    if answer[0] == 1:
        items = Parser(text).items
        return "ok", tuple(sorted(items[i][0] for i in sources))
    if answer[0] in (2, 4, 5):
        return flow.cases.straight.reply(text, answer)
    assert answer[0] in (0, 9, 10, 11)
    return flow.LIMIT if answer[0] == 9 else None


def request(text):
    n = len(text.encode()) + 2
    return text, n, n, 0, n


def bounds(smoke):
    for k in (0, 1, 128 if smoke else 8192):
        lines = ["fn pair(a:&bool,z:&bool)->&bool{if true{return z}else{return a}}",
                 "fn pass(z:&bool,a:&bool)->&bool{"]
        last = "z"
        for i in range(k):
            lines.append(f"let v{i}={last}")
            last = f"v{i}"
        lines.append("return pair(a," + last + ")}")
        text = "\n".join(lines)
        n = len(Parser(text).items)
        yield (text, n, n, 0, 2), ("ok", ("a", "z"))
        yield (text, n-1, n, 0, 2), flow.LIMIT
        yield (text, n, n, 0, 1), flow.LIMIT


def edits(draws=30000):
    rng = random.Random(2671)
    choose = rng.choice
    bases = [s for s, _ in chain(cases.frozen(), cases.matrix())]
    seen = set()
    for i in range(draws):
        text = choose(bases)
        if i % 3 == 0:
            at = rng.randrange(len(text))
            part = choose((" ", "", "\n", "//", "mut ", "&", "🙂", "{", "}", ","))
            text = text[:at] + part + text[at+rng.randrange(3):]
        elif i % 3 == 1:
            words = list(re.finditer(r"\b\w+\b", text))
            word = choose(words)
            part = choose(("let", "var", "return", "true", "1", choose(words)[0], "k", "x"))
            text = text[:word.start()] + part + text[word.end():]
        else:
            mapping = {k: choose(("g", "f", "v", "a", "Z")) + str(rng.randrange(11))
                       for k in ("z", "a", "k", "f", "source", "use", "b")}
            text = re.sub(r"\b\w+\b", lambda m: mapping.get(m[0], m[0]), text)
        if text not in seen:
            seen.add(text)
            yield request(text), None


def check(runners, label, rows, decode_row=decode):
    counts = Counter()
    digest = sha256()
    while block := list(islice(rows, flow.BATCH)):
        batch, expected = zip(*block, strict=True)
        data, raw = flow.execute(runners, batch)
        digest.update(data)
        digest.update(raw)
        for args, want, row in zip(batch, expected, flow.decode(raw), strict=True):
            text = args[0]
            actual = decode_row(text, row)
            if label != "edits":
                assert want == actual, (label, text[:400], want, actual, row)
            if actual is not None and actual != flow.LIMIT:
                full = oracle(text, row[1])
                assert full == actual, (text[:400], actual, full)
            elif label == "edits":
                assert actual is None
            counts[actual[0] if actual else "outside"] += 1
    print(label, sum(counts.values()), dict(sorted(counts.items())), digest.hexdigest(), flush=True)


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
        probe = "substitute_probe.c"
        if args.kits:
            code = flow_kit.emit(args.kits, program().encode())
            print("c", len(code), sha256(code).hexdigest())
            runners = flow_kit.build(root, code, probe, args.sanitize)
        else:
            runners = names_check.build(root, args.smoke, args.sanitize, program, probe)
        print("sanitize", args.sanitize, *runners, flush=True)
        for fn in (cases.frozen, cases.matrix, cases.widths):
            check(runners, fn.__name__, ((request(s), a) for s, a in fn()))
        check(runners, "outside", ((request(s), None) for s in cases.excluded()))
        check(runners, "bounds", bounds(args.smoke))
        if not args.smoke:
            check(runners, "edits", edits())


if __name__ == "__main__":
    main()
