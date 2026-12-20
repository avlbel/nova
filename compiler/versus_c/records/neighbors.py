"""An adjacent result can require the same change or have to stay fixed."""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import invoke
from versus_c.records.bench import Kernel
from versus_c.records.domain import TASKS, HERE, boundaries, source, record, reference, pack, width
from versus_c.records.fieldpass import Carry
from versus_c.residue.kernels import build, digest


def mistake(task):
    good = source(task, True).split("\n\n", 3)
    old = source(task).split("\n\n", 3)
    assert len(good) == len(old) == 4
    good[2] = old[2].replace("v / 16", "v / 24") if task == "telemetry" else old[2]
    text = "\n\n".join(good)
    assert text != source(task, True)
    return text


def samples(task):
    if task == "raster":
        data = [(n, n, n) for n in range(256)]
    elif task == "fare":
        data = [(n, 1, 0) for n in range(4096)]
    elif task == "page":
        data = [(n // 256, n % 256, 0) for n in range(4096)]
    else:
        data = [(n, 3, n // 64, n % 64) for n in range(4096)]
    data.extend(boundaries(task))
    rng = Random(201227)
    data.extend(
        tuple(rng.getrandbits(64) for _ in range(width(task))) for _ in range(8192 - len(data))
    )
    return data


def comparison(task):
    rows = samples(task)
    n = len(rows)
    before = reference(task, rows)
    good = reference(task, rows, True)
    bad = good.copy()
    if task == "telemetry":
        bad[-n:] = [record(task, r)[1] // 24 for r in rows]
    else:
        bad[-n:] = before[-n:]
    assert before[: -2 * n] == good[: -2 * n] and good[:-n] == bad[:-n]
    return rows, before, good, bad


def summary(task, tokens):
    texts = (source(task), source(task, True), mistake(task))
    compilers = []
    for text in texts:
        c = Compiler(text)
        c.build(True)
        compilers.append(c)
    rows, before, good, bad = comparison(task)
    n = len(rows)
    defect = [i for i in range(n) if good[i - n] != bad[i - n]]
    i = defect[0]
    return dict(
        task=task,
        sources=[digest(text.encode()) for text in texts],
        signatures_and_effects_equal=all(c.info == compilers[0].info for c in compilers),
        samples=n,
        changes=[
            sum(x != y for x, y in zip(a, b, strict=True))
            for a, b in ((before[-2 * n : -n], good[-2 * n : -n]), (before[-n:], good[-n:]))
        ],
        defects=[0, len(defect)],
        example=[rows[i], record(task, rows[i]), good[i - 2 * n], good[i - n], bad[i - n]],
        input=tokens(texts[0]),
        read=tokens("\n\n".join(texts[0].split("\n\n")[1:3]) + "\n"),
        output=tokens("\n\n".join(texts[1].split("\n\n")[1:3]) + "\n"),
    )


def check(sanitize):
    totals = Counter()
    with tempfile.TemporaryDirectory() as work:
        for task in TASKS:
            rows, old, good, bad = comparison(task)
            for label, text, expected in (
                ("original", source(task), old),
                ("correct", source(task, True), good),
                ("wrong", mistake(task), bad),
            ):
                for tool in ("gcc", "clang"):
                    for mode, cls in (("base", Compiler), ("carry", Carry)):
                        folder = Path(work) / f"{task}_{label}_{tool}_{mode}"
                        build(folder, tool, Kernel(text, mode, task, cls), sanitize)
                        got = invoke(folder / "app", pack(rows))[0]
                        assert got == expected
                        if label == "wrong":
                            assert got[: -len(rows)] == good[: -len(rows)] and got != good
                        totals[label] += 1
    print(dict(totals))


def report(save, verify):
    file = HERE / "neighbors.json"
    if save or verify:
        from trials.repair.play import token_counter

        tok = token_counter()
        data = [summary(t, tok) for t in TASKS]
        if save:
            with file.open("x") as f:
                print(json.dumps(data, indent=2), file=f)
        assert json.loads(json.dumps(data)) == json.loads(file.read_text())
    for task, item in zip(TASKS, json.loads(file.read_text()), strict=True):
        compare = summary(task, lambda _: None)
        assert json.loads(json.dumps(compare)) == {
            **item,
            "read": None,
            "input": None,
            "output": None,
        }
        print(
            task,
            *(
                item[k]
                for k in (
                    "input",
                    "read",
                    "output",
                    "changes",
                    "defects",
                    "signatures_and_effects_equal",
                    "example",
                )
            ),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    for flag in ("check", "sanitize", "save", "verify"):
        g.add_argument("--" + flag, action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.check or args.sanitize:
        check(args.sanitize)
    else:
        report(args.save, args.verify)
