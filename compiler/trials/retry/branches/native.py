"""Measure only the new Queue solutions, retaining the control and translation units of #390."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

from round import HERE, RETRY
from cards import digest
from collect import accepted
import forge
from issue import compile_nova
from records import save_csv, table
import scoring
import wq_measure as bench
from wq_seal import verify
from zed.series import zed

SEEDS = 29122, 29123
BASE = {"Q":forge.BASE["Q"]}


def issue(dest, task, b, name, raw):
    assert task == "Q"
    if name == "nova":
        return compile_nova(dest,raw)
    if name == "zed":
        times = []
        info = zed(dest,task,b,timings=times)
        unit, adapter, driver, link = times
        assert not info.pop("lib") and sum(times) == info["build_ns"]
        return dict(info, emit_ns=0, driver_ns=driver, link_ns=link, unit_ns=unit+adapter)
    return forge.build(dest,task,b,name)


@contextmanager
def study():
    with patch.multiple(bench, BASE=BASE, OTHERS=(*forge.OTHERS,"zed"), build=issue, SEEDS=SEEDS), \
         patch.multiple(scoring, BASE=BASE, SEEDS=SEEDS):
        yield


def expected():
    refs = {(int(r["block"]),r["name"]): r["sha"] for r in table(RETRY/"measurements/builds-29102.csv")
            if r["task"] == "Q" and not r["source"]}
    for line in (RETRY/"zed/queue/checked.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["block"] in range(6):
            assert refs.setdefault((row["block"],"zed"),row["sha"]) == row["sha"]
    assert set(refs) == {(b,name) for b in range(6) for name in (*BASE["Q"],*forge.OTHERS,"zed")}
    return refs


def compare(rows):
    got = {(int(r["block"]),r["name"]): r["sha"] for r in rows if not r["source"]}
    refs = expected()
    assert got == refs, [k for k in refs if refs[k] != got.get(k)]


def measure(vectors, checks, out):
    if os.sched_getaffinity(0) != {0}:
        raise SystemExit("use taskset -c 0")
    verify()
    files, people = accepted(checks)
    out.mkdir()
    save_csv(out/"results.csv", people)
    meta = bench.environment()
    meta["start"] = bench.stamp()
    meta["tools"]["zedc"] = [sp.check_output(["zedc","--version"],text=True).strip(),
                             digest(Path(shutil.which("zedc")).read_bytes())]
    with study():
        for seed in SEEDS:
            with TemporaryDirectory() as work:
                bench.series(seed,files,vectors,out,Path(work))
            compare(table(out/f"builds-{seed}.csv"))
    meta["end"] = bench.stamp()
    (out/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("vectors", type=Path)
    p.add_argument("checks", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    measure(args.vectors, args.checks, args.out)
