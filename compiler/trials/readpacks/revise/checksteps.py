"""Verify the extra installed path independently of the kit used for grading."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
from revision import BLOCKS, HERE, patch, correct, versions, runpacks
from replay import replay


def corpus(records):
    programs = json.loads((HERE/"programs.json").read_text())
    unique = set()
    for task in "ER":
        unique.update(correct(task))
        for i in BLOCKS:
            unique.update(versions(i,task))
        for group in programs[task]:
            unique.update(group)
    for row in records:
        for phase in ("first","final"):
            unique.add(patch(row["group"],row["task"],row[phase]["expr"]))
    return sorted(unique)


def compare(original, installed):
    records = replay()
    runpacks.native.checked_kit(original)
    for kit in (original,installed):
        sp.run(["sha256sum","-c","--quiet","--strict","SHA256SUMS"],check=True,cwd=kit)
    for name in ("check","check-series","prefix.h","c11.sh"):
        assert (original/name).read_bytes() == (installed/name).read_bytes()
    archived = HERE.parents[2]/"bootstrap"/"split-cost"
    fingerprint = sha256((installed/"emit").read_bytes()).hexdigest()
    for series in ("first","repeat"):
        builds = json.loads((archived/series/"builds.json").read_text())["builds"]
        assert builds["owner_gcc_split"]["binary"][1] == fingerprint
    modules = corpus(records)
    for src in modules:
        commands = [kit/"emit" for kit in (original,installed)]
        a,b = [sp.run([exe,"--diagnostics=json"],input=src.encode(),capture_output=True,timeout=10)
               for exe in commands]
        assert a.returncode == b.returncode == 0 and not (a.stderr or b.stderr)
        assert a.stdout and a.stdout==b.stdout
    print(len(modules),"distinct modules, C matched", fingerprint)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("installed",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    compare(args.original.resolve(),args.installed.resolve())
