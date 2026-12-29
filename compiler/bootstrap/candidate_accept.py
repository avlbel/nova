"""Verify the installed B4 candidate, including previous diagnostics and both arrays."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_install_fail
import dual_check
from dual_order import checks
from candidate_archive import profile
from front_audit import SAVED,samples,row_bytes
from front_cost import extra
from dual_cost import extra as original
from loan_kits import manifest
import loan_install
from pair_check import MINI
from series_replay import HERE, TAGS

DATA = HERE/"pair-install"


def matrix():
    data = json.loads((DATA/"matrix.json").read_bytes())
    with TemporaryDirectory() as work:
        for family,file in dual_check.FAMILIES.items():
            (Path(work)/file).write_text(json.dumps(data[family]))
        assert dual_check.matrices(Path(work))[1]==data
    return data


def standalone(root,dest,data):
    # Recreate the flat kit naming used by the earlier installation checks.
    for family in data:
        for tag in TAGS:
            for mode in ("e0c0p0","e1c1p1"):
                source = root/family/tag/mode/"kit"
                folder = dest/family/(tag if mode=="e0c0p0" else tag+"-"+mode)
                shutil.copytree(source,folder)
                files = manifest(folder)
                assert files=={name:data[family][tag][mode][name][1] for name in files}


def previous(kits,data):
    programs = samples()
    reference = json.loads((SAVED/"prefix.json").read_bytes())
    lines = [row_bytes(row) for row in reference["records"]]
    assert len(programs)==len(lines)==975
    with TemporaryDirectory() as tmp:
        for family in data:
            for tag in TAGS:
                for mode in dual_check.MODES:
                    path = kits/family/tag/mode/"kit"
                    hashes = manifest(path)
                    assert hashes=={k:data[family][tag][mode][k][1] for k in hashes}
                    assert checks(path,programs,Path(tmp))==lines
                    print(family,tag,mode,len(lines),hashes["SHA256SUMS"],flush=True)


def reissue(kits,data,jobs):
    base = loan_install.probes
    errors = [(raw,new,[]) for group in (original(),extra())
              for name,(raw,_,new) in group.items() if name!="write"]
    rows = (HERE/"pair-results/diagnostics.jsonl").read_bytes().splitlines()
    table = {r["name"]:r["after"] for r in map(json.loads,rows[1:])}
    for name in ("ok-two","ok-else","type-two","no-three","no-branches","order-two"):
        diag = table[name]
        reply = profile(diag) if diag else b""
        errors.append(((MINI/(name+".txt")).read_bytes(),reply,[]))

    def probes(shrink):
        return [*base(shrink),*errors]

    with patch.object(loan_install,"probes",probes):
        loan_install.audit(data,kits,jobs)


def negative(kits,data,work):
    # Supply the new matrix to the old failure injector, leaving its
    # manifest and executable-bit checks intact.
    def references(path):
        assert path==DATA/"matrix.json"
        return data

    with patch.object(loan_install,"references",references):
        array_install_fail.verify(work,kits/"B-plain",kits/"B",DATA/"matrix.json")


if __name__=="__main__":
    p = ArgumentParser()
    inputs = p.add_mutually_exclusive_group(required=True)
    for cmd in ("reissue","verify","negative","previous"):
        inputs.add_argument("--"+cmd,type=Path)
    p.add_argument("--jobs",type=int,choices=range(1,5),default=3)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    data = matrix()
    if args.verify:
        loan_install.validate(data,json.loads(args.verify.read_bytes()))
    elif args.previous:
        previous(args.previous.resolve(strict=True),data)
    else:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            kits = root/"kits"
            standalone((args.reissue or args.negative).resolve(strict=True),kits,data)
            if args.negative:
                negative(kits,data,root)
            else:
                reissue(kits,data,args.jobs)
