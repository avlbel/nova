"""Cross-check all participants with one frozen source corpus and independent oracle."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from time import monotonic_ns
from unittest.mock import patch

from lookup import HERE, choose, passing
import prepare as old
from model import digest, frame, inputs, probes, fingerprints

CC = old.CC
EXTRA = ("lookup","lookup_root")
NOVA = old.NOVA+EXTRA
MANUAL = old.MANUAL+("condition",)
ALL = *MANUAL,*NOVA,"cpp","rust","goose","zig","blood"
BLOOD = ("package.blood","blood_adapter.c","blood_boundary.c")
NATIVE = {"zig","blood","rust"}


def sources():
    raw,plans,exports = old.sources()
    text = (old.HERE/"profile.nova").read_text()
    c = passing.Compiler(text,opt_ranges=True)
    stock = c.build(library=True)
    assert raw["stock"].startswith(stock)
    adapter = raw["stock"][len(stock):]
    for depth,name in enumerate(EXTRA):
        code,plan = choose(c,stock,"scan",levels=depth)
        info = plan["scan"]["step"]
        assert (info["bits"],info["above"],info["levels"]) == (7,64,depth)
        plans[name] = plan
        raw[name] = code+adapter
    for name,file in (("zig","profile.zig"),("blood","profile.blood"),("condition","condition.c")):
        raw[name] = (HERE/file).read_text()
    assert set(raw)==set(ALL)
    return raw,plans,exports


def blood(root,cc,text,opts,verify):
    base = root/("blood-"+cc)
    base.mkdir()
    path = base/"fixture"
    path.mkdir()
    # The tool requires cache and source checkout to be disjoint.
    (path/".git").mkdir()
    shutil.copyfile(HERE/"package.blood",path/"package.blood")
    (path/"lib.blood").write_text(text)
    env = dict(os.environ,HOME=str(base),TMPDIR=str(base),BLOOD_CACHE_DIR=str(base/"cache"))
    p = sp.run(["blood","build","fixture","--release","--emit","staticlib","--emit-header",
                "out.h","-o","work.a"],env=env,cwd=path,capture_output=True,timeout=120)
    assert not p.returncode,(p.stdout,p.stderr)
    adapter = (HERE/"blood_adapter.c").read_text()
    assert "blood_profile(data, n, out, 16);\n    if (blood_last_trap_code() != 0) abort();" in adapter
    (root/"adapter.c").write_text(adapter)
    include = "-I"+str(path)
    old.run(root,cc,"-std=c11",*opts,include,"-c","adapter.c","-o","adapter.o")
    libs = ["adapter.o",str(path/"work.a")]
    if verify:
        shutil.copyfile(HERE/"blood_boundary.c",root/"boundary.c")
        old.run(root,cc,"-std=c11",*opts,include,"boundary.c",*libs,
                "-lm","-ldl","-pthread","-o","boundary")
        old.run(root,"./boundary")
    return libs


def driver_text(name):
    text = (old.HERE/"driver.c").read_text()
    if name=="blood":
        for before,after in (
            ("int main(","void profile_enter(void);\nvoid profile_leave(void);\n\nint main("),
            ("    do {","    profile_enter();\n    do {"),
            ("    return 0;\n}","    profile_leave();\n    return 0;\n}")):
            assert text.count(before)==1
            text = text.replace(before,after)
    return text


def build(root,cc,name,text,*,san=False,verify=False):
    if name not in ("zig","blood"):
        with patch.object(old,"NOVA",NOVA):
            result = old.build(root,cc,name,text,san=san,verify=verify)
        if name in NOVA and not san:
            rows = old.run(root,"size","-A","solution.o").splitlines()
            result["rodata"] = sum(int(r.split()[1]) for r in rows if r.startswith(".rodata"))
        return result
    assert not san
    opts = old.flags(cc,False)
    start = monotonic_ns()
    if name=="zig":
        (root/"solution.zig").write_text(text)
        old.run(root,"zig","build-obj","solution.zig","-O","ReleaseFast","-fPIC","-fstrip",
                "-fllvm","-femit-bin=solution.o")
        libs = ["solution.o"]
    else:
        libs = blood(root,cc,text,opts,verify)
    (root/"driver.c").write_text(driver_text(name))
    old.run(root,cc,"-std=c11",*opts,*(["-DVERIFY"] if verify else []),"-c","driver.c","-o","driver.o")
    old.run(root,cc,"driver.o",*libs,"-lm","-ldl","-pthread","-o","exec")
    ns = monotonic_ns()-start
    data = (root/"exec").read_bytes()
    return dict(source=digest(text.encode()),sha=digest(data),bytes=len(data),build_ns=ns)


def keys():
    return [(cc,n,san) for cc in CC for n in ALL
            for san in ((False,) if n in NATIVE else (False,True))]


def cases():
    assert fingerprints()==(old.HERE/"fingerprints.json").read_text()
    records = [frame(t) for t in (*probes(),*inputs().values())]
    assert len(records)==70
    return b"".join(x for x,_ in records),b"".join((1).to_bytes(8,"little")+y for _,y in records)


def validate():
    raw,plans,exports = sources()
    feed,reply = cases()
    for cc,n,san in keys():
        with TemporaryDirectory() as work:
            wd = Path(work)
            data = build(wd,cc,n,raw[n],san=san,verify=True)
            p = sp.run([wd/"exec"],input=feed,cwd=wd,capture_output=True,timeout=60,env=old.CHECK_ENV)
            assert not p.returncode and not p.stderr and p.stdout==reply,(cc,n,san,p.stderr[:1000])
            row = dict(cc=cc,name=n,san=san,source=data["source"],cases=70,reply=digest(reply))
            if n in NOVA and not san:
                assert data["exports"]==exports
                row.update({k:data[k] for k in ("exports","text","object","rodata")})
                row["plan"] = plans.get(n,{})
            print(json.dumps(row,sort_keys=True),flush=True)


def checked():
    rows = [json.loads(l) for l in (HERE/"checked.jsonl").read_text().splitlines()]
    saved = [json.loads(l) for l in (old.HERE/"checked.jsonl").read_text().splitlines()]
    assert [{k:v for k,v in r.items() if k!="rodata"} for r in rows if r["name"] in old.ALL]==saved
    raw,plans,exports = sources()
    reply = digest(cases()[1])
    for (cc,n,san),row in zip(keys(),rows,strict=True):
        assert (row["cc"],row["name"],row["san"])==(cc,n,san)
        assert row["source"]==digest(raw[n].encode()) and row["cases"]==70 and row["reply"]==reply
        if n in NOVA and not san:
            assert row["plan"]==json.loads(json.dumps(plans.get(n,{}))) and row["exports"]==exports
            assert row["text"]>0 and row["rodata"]>=0 and len(row["object"])==64
    return raw,{(r["cc"],r["name"]):r for r in rows if not r["san"]}


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    validate()
