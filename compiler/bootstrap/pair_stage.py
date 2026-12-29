"""Reproduce the two-owner experiment without changing any installed inputs."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from loan_kits import manifest
from series_replay import HERE, TAGS

DATA = Path(__file__).resolve().parent/"pair-stage"
ANCHOR = {
    "before.sh": "c358eb99a30dbd7471f5d4546b938d85e5f2c22d7a08418e72c6fc2d9699fe42",
    "before.txt": "f4d0d281be47551d22ec0214efcbb2b2eb7ab1a81c22f1c50a6fa762699e2b48",
    "after.sh": "ecb16a5b8b08e5b187cf05806cc64eaa432eed65c42c748385a3704b4059b093",
    "after.txt": "f71559d3795afb688556ff116a259b8ddaf3a41bfa12e57cc6fa2b814cc7b860",
}
GUARD = b'            print "                if owner_count == 2 && row.kind != 1 { row = verdict(5, 0, 0, 0) }"\n'
MODES = "before","probe","after"


def tree(root,version):
    assert version in MODES
    base = root/version
    dest = base/"bootstrap"
    dest.mkdir(parents=True)
    shutil.copyfile(HERE.parent/"runtime01.h",base/"runtime01.h")
    for suffix in ("sh","nova","c","h"):
        for file in HERE.glob("*."+suffix):
            shutil.copyfile(file,dest/file.name)
    for name,suffix in (("owner_sources.sh",".sh"),("owner_emit.nova",".txt")):
        filename = ("before" if version=="before" else "after")+suffix
        data = (DATA/filename).read_bytes()
        assert sha256(data).hexdigest()==ANCHOR[filename]
        if version=="probe" and suffix==".sh":
            assert data.count(GUARD)==1
            data = data.replace(GUARD,b"")
        (dest/name).write_bytes(data)
    return dest


def known(shrink,tag):
    name = "shrink" if shrink else "plain"
    record = json.loads((HERE/"front-order"/(name+".json")).read_text())[tag]["e0c0p0"]
    return {k:v[1] for k,v in record.items() if k not in
            ("generator.c","check.c","generator.nova","check.nova")}


def compile_kit(src,dest,tag,shrink,seed):
    profile,cc = tag.split("-")
    command = ["bash","build_b4.sh","--profile",profile,"--cc",cc,"--with-series"]
    if shrink:
        command.append("--array-shrink")
    command.extend(["--seed",seed,dest])
    proc = sp.run(command,cwd=src,capture_output=True,timeout=420)
    assert (proc.returncode,proc.stdout,proc.stderr)==(0,b"",b""), (tag,dest,proc)
    return manifest(dest)


def stage(root,seeds,jobs):
    root.mkdir()
    with TemporaryDirectory() as work:
        sources = {v:tree(Path(work),v) for v in MODES}
        names = {False:("A-plain","B-plain"),True:("A","B")}
        for name in ("probe","A-plain","B-plain","A","B"):
            (root/name).mkdir()
        for tag in TAGS:
            assert manifest(seeds/tag)==known(False,tag)

        def one(job):
            tag,shrink = job
            a,b = names[shrink]
            before,after = root/a/tag,root/b/tag
            old = compile_kit(sources["before"],before,tag,shrink,seeds/tag/"emit")
            assert old==known(shrink,tag)
            new = compile_kit(sources["after"],after,tag,shrink,before/"emit")
            for key in ("prefix.h","c11.sh"):
                assert old[key]==new[key]
            if tag=="owner-gcc" and not shrink:
                initial = compile_kit(sources["probe"],root/"probe"/tag,tag,False,before/"emit")
                assert initial!=new
            else:
                initial = None
            return dict(tag=tag,shrink=shrink,old=old,new=new,initial=initial)

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            return list(pool.map(one,[(tag,s) for s in (True,False) for tag in TAGS]))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("seeds",type=Path)
    p.add_argument("kits",type=Path)
    p.add_argument("--jobs",type=int,default=2)
    a = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(json.dumps(stage(a.kits.resolve(),a.seeds.resolve(),a.jobs),sort_keys=True,indent=1))
