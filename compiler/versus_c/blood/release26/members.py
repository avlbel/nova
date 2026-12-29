"""Rebuild the four release libraries, identify their compilation units by exports."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

from compare26 import BASE_BUILD, FILES, HERE, PROGRAMS, RELEASES, matrix, r


def objects(archive):
    def read(*cmd):
        return sp.check_output(cmd,cwd=archive.parent)
    members = read("ar","t",archive.name).decode().splitlines()
    assert len(set(members))==len(members)
    defs = read("nm","-A","-g","--defined-only",archive.name).decode().splitlines()
    names = {f"client{i}" for i in range(8)}
    exports = [line for line in defs if line.split()[-1] in names]
    assert len(exports)==8 and {line.split()[-1] for line in exports}==names
    member, = {line.split(":")[1] for line in exports}
    data = {x:read("ar","p",archive.name,x) for x in members}
    return data[member], Counter(data.values())


def verify(root, old, new):
    builds = {b["name"]:b for b in r.native.read(HERE/"first/builds.csv")}
    products = json.loads((HERE/"first/products.json").read_text())
    for task in r.native.TASKS:
        results = []
        for mode,dist in (("blood25",old),("blood",new)):
            key = mode,task,0
            name = r.native.name(key)
            folder = root/name
            with patch.dict(os.environ,PATH=str(dist)+os.pathsep+os.environ["PATH"]):
                assert Path(shutil.which("blood")).resolve()==(dist/"blood").resolve()
                assert r.digest((dist/"blood").read_bytes())==RELEASES[mode][1]
                row = BASE_BUILD(None,folder,("blood",task,0),matrix(PROGRAMS)[key],False)
            assert row["binary"]==builds[name]["binary"]
            for filename in FILES:
                assert r.digest((folder/filename).read_bytes())==products[name][filename][1]
            results.append(objects(folder/"work.a"))
        (a,old_objects),(b,new_objects) = results
        assert a==b
        print(task, "client0..7",len(a),r.digest(a),"members",old_objects.total(),
              new_objects.total(),"common",(old_objects & new_objects).total())


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("old",type=Path)
    p.add_argument("new",type=Path)
    args=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work),args.old.resolve(),args.new.resolve())
