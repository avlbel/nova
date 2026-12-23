"""B1. Controlled comparison of C compiler binding modes with identical inputs."""

from argparse import ArgumentParser
import csv
from pathlib import Path
import re
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import compare as c
import measure
import verify as v

MODES = ("pic", "local", "exe")
CC = ("gcc", "clang")
LANGS = ("c", "nova", "ir")
PREDICATES = ("digit", "letter", "newline", "paired")


class Study:
    VARIANTS = tuple(
        f"{cc}-{mode}-{lang}" for cc in CC for mode in MODES for lang in LANGS
    ) + tuple(f"{cc}-block-nova" for cc in CC)

    def __init__(self, repeat):
        self.SEED = 2301 + int(repeat)

    @staticmethod
    def baseline(key):
        cc, mode, _ = key.split("-")
        return f"{cc}-{'local' if mode == 'block' else mode}-c"

    @staticmethod
    def build(root, key, driver):
        folder = root / key
        folder.mkdir(exist_ok=True)
        exe = folder / "run"
        cc, mode, lang = key.split("-")
        flags = ["-O2", "-std=c11"]
        if mode != "exe":
            flags += ["-fPIC"]
        if mode in ("local", "block"):
            flags += ["-fno-semantic-interposition"]
        start = perf_counter_ns()
        src = c.SRC / "manual.c"
        if lang != "c":
            output = folder / "lexer.c"
            opt = ["--opt-ir"] if lang == "ir" else []
            sp.run(
                [
                    sys.executable,
                    "-S",
                    v.HERE.parent / "nova01.py",
                    "--library",
                    "--emit-c",
                    *opt,
                    v.HERE / "lexer.nova",
                    "-o",
                    output,
                ],
                check=True,
            )
            if mode == "block":
                text = output.read_text()
                for name in PREDICATES:
                    signature = f"\nbool fn_{name}("
                    assert text.count(signature) == 1
                    text = text.replace(
                        signature, "\n__attribute__((noinline))" + signature
                    )
                output.write_text(text)
            src = v.HERE / "bridge.c"
        sp.run([cc, *flags, "-I", folder, src, driver, "-o", exe], check=True)
        return exe, perf_counter_ns() - start


def inspect(root, study):
    driver = c.compile_driver(root, "inspect", c.SRC / "measure.c")
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["key", "symbol", "size", *PREDICATES, "quote_end"])
    for key in study.VARIANTS:
        exe, _ = study.build(root, key, driver)
        symbol = "scan" if key.endswith("-c") else "fn_scan"
        nm = sp.check_output(["nm", "-S", exe], text=True).splitlines()
        (size,) = [
            int(line.split()[1], 16) for line in nm if line.endswith(" T " + symbol)
        ]
        code = sp.check_output(
            ["objdump", "-d", f"--disassemble={symbol}", exe], text=True
        )
        assert f"<{symbol}>:" in code
        calls = [
            len(re.findall(r"\bcallq?\s+[0-9a-f]+ <fn_" + name + r"(?:[.>])", code))
            for name in (*PREDICATES, "quote_end")
        ]
        w.writerow([key, symbol, size, *calls])


def check(root, study, length, random):
    driver = c.compile_driver(root, "probe", v.HERE / "probe.c")
    audit = v.Audit({key: study.build(root, key, driver)[0] for key in study.VARIANTS})
    audit.compare((s for _, s in v.corpus()), parse_all=True, capacity=True)
    audit.compare(v.special(), parse_all=True, capacity=True)
    audit.compare((s for _, s in c.documents()))
    audit.report()
    audit.compare(v.short(length))
    audit.compare(v.fuzz(random, 2300))
    audit.report()


def changes(data, rounds):
    print("order doc cc language before after p25 p50 p75 wins")
    for order in ("ab", "ba"):
        for doc, _ in c.documents():
            for cc in CC:
                for lang in LANGS:
                    for before, after in (
                        ("pic", "local"),
                        ("pic", "exe"),
                        ("local", "block"),
                    ):
                        if after == "block" and lang != "nova":
                            continue

                        def values(mode):
                            return [
                                data[order, r, doc, f"{cc}-{mode}-{lang}"][0]
                                for r in range(rounds)
                            ]

                        ratios = [b / a for a, b in zip(values(before), values(after))]
                        q = (
                            quantiles(ratios, n=4, method="inclusive")
                            if rounds > 1
                            else [median(ratios)] * 3
                        )
                        print(
                            order,
                            doc,
                            cc,
                            lang,
                            before,
                            after,
                            *(round(x, 4) for x in q),
                            sum(x < 1 for x in ratios),
                        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    group.add_argument("--inspect", action="store_true")
    group.add_argument("--check", action="store_true")
    p.add_argument("--length", type=int, default=6)
    p.add_argument("--random", type=int, default=100000)
    p.add_argument("--small", action="store_true")
    p.add_argument("--repeat", action="store_true")
    args = p.parse_args()
    study = Study(args.repeat)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.new:
            measure.run(root, args.new, args.small, study)
        elif args.inspect:
            inspect(root, study)
        elif args.check:
            check(root, study, args.length, args.random)
    if args.match or args.new:
        changes(
            measure.verify(args.match or args.new, args.small, study),
            1 if args.small else measure.ROUNDS,
        )
