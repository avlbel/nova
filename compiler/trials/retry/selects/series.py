"""Descriptive cross-check of shared profiles, without combining different measurements."""
from collections import defaultdict
import csv
from itertools import product
import json
from pathlib import Path
from statistics import median
import sys

HOME = Path(__file__).resolve().parent
sys.path.insert(0,str(HOME.parent/'profile'))
from model import inputs, fingerprints, truth, FIELDS
STUDIES = (("classify",29251,30,112),("counts",30111,96,112),
           ("group",30131,96,124),("selects",30141,144,124))
CC = ("gcc","clang")
COMMON = ("inplace","value","condition","stock","cpp","rust","goose","zig","blood")
FILES = ("driver.c","driver_blood","fingerprints.json","goose_adapter.c","package.blood",
         "blood_adapter.c","blood_boundary.c")


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def prepared(env):
    return [env[k] for k in ("cpu","tools","host","affinity")]+[env["sources"][k] for k in FILES]


def check():
    known = {}
    identity = None
    participants = None
    data = inputs()
    assert (HOME.parent/"profile/fingerprints.json").read_text()==fingerprints()
    assert sorted(data["source"])==sorted(data["shuffle"])
    for part,text in data.items():
        fields = dict(zip(FIELDS,truth(text),strict=True))
        print(part,"bytes",fields["bytes"],"LF",fields["lines"],"words",fields["words"])
    print("study seed pairs outside_self cpp_below_one min_cpp max_cpp")
    for study,first,count,n in STUDIES:
        root = HOME.parent/study
        runs = root/"runs"
        env = json.loads((runs/"env.json").read_text())
        if identity is None:
            identity = prepared(env)
        assert prepared(env)==identity and env["affinity"]==[0]
        saved = read(root/"score/cells.csv")
        assert len(saved)==n*2
        for seed in range(first,first+2):
            builds = read(runs/f"builds-{seed}.csv")
            assert len(builds)==28
            keys = set()
            for row in builds:
                key = row["cc"],row["name"]
                assert key not in keys and int(row["seed"])==seed
                keys.add(key)
                stamp = tuple(row[k] for k in ("source","object","text","sha","bytes"))
                assert known.setdefault(key,stamp)==stamp
            participants = keys if participants is None else participants & keys
            assert known["clang","inplace"][1:]==known["clang","value"][1:]
            assert known["gcc","inplace"][1:]!=known["gcc","value"][1:]
            if study=="selects":
                assert known["clang","fold"][1:]==known["clang","inner"][1:]
            ratios = defaultdict(list)
            for row in read(runs/f"pairs-{seed}.csv"):
                assert int(row["seed"])==seed
                key = row["cc"],row["part"],row["a"],row["b"]
                assert int(row["round"])==len(ratios[key])
                ratios[key].append(int(row["b_ns"])/int(row["a_ns"]))
            assert len(ratios)==n and all(len(v)==count for v in ratios.values())
            summary = {(r["cc"],r["part"],r["base"],r["name"]):float(r["ratio"])
                       for r in saved if int(r["seed"])==seed}
            assert summary=={k:median(v) for k,v in ratios.items()}
            self_pairs = [v for k,v in summary.items() if k[2]==k[3]]
            cpp = [v for k,v in summary.items() if k[2:]==("inplace","cpp")]
            assert len(self_pairs)==len(cpp)==4
            print(study,seed,n*count,sum(not .95<=x<=1.05 for x in self_pairs),
                  sum(x<1 for x in cpp),f"{min(cpp):.6f}",f"{max(cpp):.6f}")
    assert participants==set(product(CC,COMMON))
    print("common",len(participants),"distinct ELF",len({known[k][3] for k in participants}))
    print("same clang object and ELF: inplace=value, fold=inner (selects)")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    check()
