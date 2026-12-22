"""Audit accepted source files and the final C emitted for the frozen input list."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nova01 import Compiler, Error
from versus_c.calls.measure import read, write
from versus_c.frozen import source as frozen_source
from versus_c.residue.kernels import HERE, digest
from versus_c.residue.lower import Experiment


def attempt(c):
    try:
        comp = c()
        return comp, comp.build(True)
    except Error as e:
        return None, str(e)


def audit(name):
    text = frozen_source(name)
    original, code = attempt(lambda: Compiler(text))
    row = dict(
        file=name,
        source=digest(text.encode()),
        accepted=int(original is not None),
        baseline=digest(code.encode()),
    )
    for mode, params in (("choose", dict(select=True)), ("joint", dict(affine="combine"))):
        c, out = attempt(lambda: Experiment(text, **params))
        if original is None:
            assert c is None and out == code, name
            sites = 0
        else:
            assert c is not None and c.info == original.info, name
            sites = len(c.cuts) + len(c.pairs)
            if sites == 0:
                assert code == out, name
        row[mode + "_sites"] = sites
        row[mode + "_changed"] = int(code != out)
        row[mode + "_hash"] = digest(out.encode())
    return row


def verify(rows):
    assert len(rows) == len(set(r["file"] for r in rows)) == 61
    accepted = sum(r["accepted"] for r in rows)
    print("accepted", accepted, "of", len(rows))
    for mode in ("choose", "joint"):
        candidates = [r for r in rows if r[mode + "_sites"]]
        changed = [r["file"] for r in candidates if r[mode + "_changed"]]
        print(
            mode,
            "sites",
            sum(r[mode + "_sites"] for r in candidates),
            "candidate files",
            len(candidates),
            "changed files",
            len(changed),
        )
        print(*changed, sep="\n")


def collect():
    return [audit(name) for name in (HERE / "corpus.txt").read_text().splitlines()]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    rows = collect()
    verify(rows)
    if args.save:
        write(args.save, rows)
    else:
        assert read(HERE / "corpus.csv") == [{k: str(v) for k, v in row.items()} for row in rows]
