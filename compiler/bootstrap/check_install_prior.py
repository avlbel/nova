"""Rebase only the test fixtures of the original series acceptance on #375."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import series_install as series
from check_install import target
from check_install_archive import extract

BASE = "cb33f271b10361187116cb3f8c08cd05ff2d5931"


def check(root, old, kits):
    # Rebuild the parent from its own Python seed. Never compare a compiler
    # after diagnostic changes to the immutable hashes of the earlier study.
    prior = root/"prior"
    extract(BASE,prior,["bootstrap/*."+ext for ext in ("nova","py","c","sh","h")]+
            ["*01.py","*01/*.py","*01.h"])
    host = prior/"compiler/bootstrap"
    fixtures, identities = [], []
    for cc in ("gcc","clang"):
        for profile in ("base","owner","counter"):
            tag = profile+"-"+cc
            dest = prior/tag
            sp.run(["bash","build_b4.sh","--profile",profile,"--cc",cc,dest],
                   cwd=host,check=True,timeout=420)
            before = series.contents(dest)
            assert before==series.contents(old/tag)
            fixtures.append("match "+tag+" "+before["SHA256SUMS"][0])
            print(fixtures[-1],flush=True)
            if profile!="base":
                expected, access = target(kits,tag,False,True,False)
                assert (kits/tag/"SHA256SUMS").read_bytes()==expected
                assert {k:m for k,(_,m) in series.contents(kits/tag).items()}==access
                identities.append("identity "+tag+" "+series.digest(kits/tag/"check-series"))

    # Supply the unmodified installer test with an isolated copy of the
    # current sources and exactly the same two programs as in the repository.
    here = root/"current/bootstrap"
    logs = here/"diagnostic-results"
    logs.mkdir(parents=True)
    (logs/"profile-install.txt").write_text("\n".join(fixtures)+"\n")
    (logs/"series-combined.txt").write_text("\n".join(identities)+"\n")
    for pattern in series.SOURCES.split():
        for item in series.HERE.glob(pattern):
            shutil.copyfile(item,here/item.name)
    for path in ("runtime01.h","versus_c/integration/sensor.nova","versus_c/stream/work.nova"):
        dst = here.parent/path
        dst.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(series.HERE.parent/path,dst)
    with patch.object(series,"HERE",here):
        series.check(root,old,kits)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("old",type=Path,help="six fresh kits without check-series")
    p.add_argument("kits",type=Path,help="four trusted kits with check-series")
    a=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        check(Path(work),a.old.resolve(),a.kits.resolve())
