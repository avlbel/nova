"""Rebuild only the candidate side with a cap on newly analyzed function bodies."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from pair_stage import compile_kit, tree, manifest, TAGS

HERE = Path(__file__).resolve().parent
LIMIT = '''        $0 == "            if ok {" {
            print "            if owner_count == 2 && (si - start > 256 || ni - first > 256) { ok = false }"
            quota++
        }
'''


def bounded(root):
    dest = tree(root,"after")
    path = dest/"owner_sources.sh"
    src = path.read_text()
    for before,after in [
        ("owner_count == 1 && !owner_pair(&stmts, start, previous_owner, si)",
         "owner_count == 1 && (si - start >= 256 || ni - first >= 256 || !owner_pair(&stmts, start, previous_owner, si))"),
        ("        /var ok = true/",LIMIT+"        /var ok = true/"),
        (" || shape != 1) exit 2"," || shape != 1 || quota != 1) exit 2")]:
        assert src.count(before)==1
        src = src.replace(before,after)
    path.write_text(src)
    return dest


def install(first,kits,jobs):
    refs = json.loads((HERE/"pair-results/kits.json").read_bytes())
    kits.mkdir()
    with TemporaryDirectory() as work:
        source = bounded(Path(work))
        for d in ("A","A-plain","probe"):
            shutil.copytree(first/d,kits/d)
        for d in ("B","B-plain"):
            (kits/d).mkdir()

        def one(case):
            row = case.copy()
            tag,shrink = row["tag"],row["shrink"]
            assert tag in TAGS
            suffix = "" if shrink else "-plain"
            seed = kits/("A"+suffix)/tag
            assert manifest(seed)==row["old"]
            fresh = kits/("B"+suffix)/tag
            row["new"] = compile_kit(source,fresh,tag,shrink,seed/"emit")
            if row["initial"]:
                assert manifest(kits/"probe"/tag)==row["initial"]
            for key in ("prefix.h","c11.sh"):
                assert row["old"][key]==row["new"][key]
            return row

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            return list(pool.map(one,refs))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("first",type=Path)
    p.add_argument("dest",type=Path)
    p.add_argument("--jobs",type=int,default=3)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(json.dumps(install(args.first.resolve(),args.dest.resolve(),args.jobs),
                     sort_keys=True,indent=1))
