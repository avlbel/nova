"""Run reference-error predictions using only source text and allocation limits."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import tempfile

import names_check
import origin_check as origin
import precedence_cases as cases

bind = origin.bind
HERE = Path(__file__).parent


def program():
    return origin.program() + (HERE / "precedence.nova").read_text()


def baseline(runners, directed):
    batch = []
    expected = []
    for group, text, answer in directed:
        if group == "matrix":
            size = len(cases.tokens(text))
            batch.append((text, size, size))
            expected.append(answer)
    data, raw = bind.execute(runners, batch)
    counts = Counter()
    for (kind, name, at), answer in zip(
        bind.REQ.iter_unpack(raw), expected, strict=True
    ):
        if not kind:
            counts["outside"] += 1
            continue
        assert kind in (1, 2)
        predicted = (cases.OK, name, 0, 0) if kind == 1 else (cases.ESCAPE, at, 0, 0)
        counts["matched" if predicted == answer else "wrong"] += 1
    print("root alone", dict(sorted(counts.items())), sha256(data + raw).hexdigest())


def check(runners, directed):
    batch = []
    expected = []
    for group, text, answer in directed:
        size = len(cases.tokens(text))
        batch.append((text, size, size))
        expected.append(answer)
        if answer != cases.UNKNOWN:
            batch.append((text, size - 1, size))
            expected.append((cases.LIMIT, 0, 0, 0))
    data, raw = bind.execute(runners, batch)
    counts = Counter()
    for i, (row, answer) in enumerate(
        zip(bind.OUT.iter_unpack(raw), expected, strict=True)
    ):
        assert row == answer, (i, batch[i], row, answer)
        counts[row[0]] += 1
    print("requests", len(batch), dict(sorted(counts.items())))
    print("sha256", sha256(data + raw).hexdigest())


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--baseline", action="store_true")
    args = opt.parse_args()
    labeled = cases.expected()
    component, probe = (
        (origin.program, "origin_probe.c")
        if args.baseline
        else (program, "precedence_probe.c")
    )
    with tempfile.TemporaryDirectory() as work:
        runners = names_check.build(
            Path(work), args.smoke, args.sanitize, component, probe
        )
        print("sanitize", args.sanitize, *runners)
        if args.baseline:
            baseline(runners, labeled)
        else:
            check(runners, labeled)


if __name__ == "__main__":
    main()
