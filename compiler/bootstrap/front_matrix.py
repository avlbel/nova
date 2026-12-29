"""Measure profile sizes and reissue each combination from the released B4."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dual_check import matrices, DATA, FAMILIES, TAGS, MODES
from dual_order import checks
from dual_profiles import sizes
from front_audit import SAVED, samples, row_bytes
from front_stage import original as stock, stage
from loan_kits import manifest
import receiver_matrix


def scope():
    with TemporaryDirectory() as work:
        tmp=Path(work)
        staged = stage(tmp/"private")
        old, new = tmp/"old", tmp/"new"
        installed = sizes(stock(tmp/"original"),old)
        trial = sizes(staged,new)
        for profile in ("base","discard"):
            assert {p.name:p.read_bytes() for p in (old/profile).iterdir()} == {
                p.name:p.read_bytes() for p in (new/profile).iterdir()}
        for a,b in zip(installed.splitlines(),trial.splitlines(),strict=True):
            left,right = a.decode().split(), b.decode().split()
            assert left[0]==right[0] and len(left)==len(right)
            assert all(int(n)<=131072 for n in right[1:])
            print("source",*left,"=>",*right[1:])


def baseline(kits):
    expected=matrices(DATA)[1]["B"]
    for tag in TAGS:
        ref=expected[tag]["e0c0p0"]
        files=manifest(kits/tag)
        assert files=={name:ref[name][1] for name in files}


def build(kits, root, jobs, *, installed=False):
    root.mkdir()
    original=receiver_matrix.build
    for family,name in FAMILIES.items():
        def issue(*args,installed_shrink):
            assert installed_shrink
            return original(*args,installed_shrink=family=="B")
        with patch.multiple(receiver_matrix,baseline=baseline,stage=stage,build=issue):
            result=receiver_matrix.run(kits,root/family,jobs,unchanged=installed)
        (root/name).write_text(json.dumps(result,sort_keys=True,indent=1)+"\n")
        if installed:
            assert (root/name).read_bytes() == (SAVED/name).read_bytes(), family
        print("built",family,flush=True)


def validate(folder, reissue):
    _,new,metrics=matrices(folder)
    _,old,_=matrices(DATA)
    ref=json.loads((SAVED/"prefix.json").read_text())
    programs=samples()
    lines=[row_bytes(r) for r in ref["records"]]
    cells={}
    with TemporaryDirectory() as tmp:
        for family in FAMILIES:
            for tag in TAGS:
                for mode in MODES:
                    prev, now = old[family][tag][mode],new[family][tag][mode]
                    for file in ("check.nova","generator.nova","check.c","generator.c","check","emit","check-series"):
                        cells.setdefault(file,[]).append(now[file][0]-prev[file][0])
                    if family=="B" and mode=="e0c0p0":
                        for name,sha in ref["tools"][tag].items():
                            if name!="trace":
                                assert now[name][1]==sha
                    if reissue:
                        path=folder/family/(tag if mode=="e0c0p0" else tag+"-"+mode)
                        actual=manifest(path)
                        assert actual=={name:now[name][1] for name in actual}
                        assert checks(path,programs,Path(tmp))==lines
    print("minimum free",metrics["free"])
    for file, values in cells.items():
        assert len(values)==64
        print(file,"delta",min(values),max(values))


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("--stock",type=Path)
    p.add_argument("--new",type=Path)
    p.add_argument("--replay",type=Path)
    p.add_argument("--jobs",type=int,choices=range(1,5),default=1)
    p.add_argument("--installed",action="store_true",help="build and verify from the actual collectors")
    opt=p.parse_args()
    if opt.installed and not opt.new:
        p.error("--installed requires --stock and --new")
    if not __debug__ or bool(opt.stock)!=bool(opt.new) or opt.new and opt.replay:
        p.error("keep assertions, pair --new with --stock or use --replay")
    scope()
    if opt.new:
        build(opt.stock.resolve(),opt.new.resolve(),opt.jobs,installed=opt.installed)
    validate(opt.new or opt.replay or SAVED, bool(opt.new or opt.replay))
