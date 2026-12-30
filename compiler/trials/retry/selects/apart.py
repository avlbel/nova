"""Direct pairs to each original C. Reuse histogram's protocol and archived C inputs."""
from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import histogram as hc
from stack_moves import audit, transform

NAMES = (*hc.BASE, *("apart_"+n for n in hc.BASE))
SEEDS = 30149, 30150
CHECKS = hc.HERE/"stack_moves.jsonl"


def inputs():
    original, frozen, _ = hc.checked()
    raw = {n:original[n] for n in hc.BASE}
    for n in hc.BASE:
        raw["apart_"+n] = transform(original["hist_"+n], True)
    entries = [json.loads(row) for row in CHECKS.read_text().splitlines()]
    refs = {(r["cc"],r["name"]):r for r in entries}
    assert len(entries) == len(refs) == 16
    expected = hc.digest(hc.base.cases()[1])
    selected = {}
    for key in product(hc.base.CC, NAMES):
        cc,n = key
        r = refs[key]
        assert r["source"] == hc.digest(raw[n].encode())
        if key in frozen:
            assert all(r[k] == v for k,v in frozen[key].items())
        else:
            assert r["reply"] == expected and r["cases_per_mode"] == 70
            assert r["passed"] and r["indexed"] and not r["wide"]
        selected[key] = r
    return raw, selected, {k:r["object"] for k,r in selected.items()}


def groups():
    return [(cc,p,a,n) for cc,p,a in product(hc.base.CC,hc.PARTS,hc.BASE)
            for n in (a,"apart_"+a)]


@contextmanager
def study():
    records = inputs()
    with patch.multiple(hc, ALL=NAMES, SEEDS=SEEDS, groups=groups,
                        checked=lambda: records, CHECKS=CHECKS), patch.object(hc.inc,"BASE",NAMES):
        yield


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--data",type=Path,default=hc.HERE/"apart")
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--measure",type=Path)
    opt.add_argument("--out",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.measure:
        with redirect_stdout(StringIO()) as checks:
            audit()
        assert checks.getvalue() == CHECKS.read_text()
        with study():
            hc.measure(args.measure)
    else:
        with study(), TemporaryDirectory() as work:
            rows = hc.report(args.data)
            path = args.out or Path(work)/"apart.csv"
            hc.old.save_csv(path,rows)
            if not args.out:
                assert path.read_bytes() == (hc.HERE/"apart.csv").read_bytes()
            print(sum(r["passed"] for r in rows),"of",len(rows))
