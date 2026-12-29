"""Build the same checked library and compare every result byte with the split/regex model."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from model import HERE, FIELDS, inputs, frame, probes, fingerprints, digest

sys.path.insert(0, str(HERE.parent/"passing"))
import passing
from forge import CHECK_ENV, FAST, SAN
from records import save_csv, table
from wq_measure import meter, sample, stamp

NOVA = "stock", "targeted", "carry", "carry_root"
MANUAL = "inplace", "value"
ALL = *MANUAL, *NOVA, "cpp", "rust", "goose"
CC = "gcc", "clang"


def sources():
    text = (HERE/"profile.nova").read_text()
    compiler = passing.Compiler(text, opt_ranges=True)
    stock = compiler.build(library=True)
    assert list(compiler.records["Stats"].items()) == [(name, "usize") for name in FIELDS]
    plain = passing.closed(compiler, 8192, 16)
    owners = dict(passing.owners(compiler, set(passing.roots(compiler, plain))))
    assert owners == {"scan":{"step"}}
    owner, = owners
    out = {"stock": stock}
    plans = {}
    out["targeted"], plans["targeted"] = passing.targeted(compiler, stock, owner)
    for n, depth in passing.LEVELS.items():
        out[n], plans[n] = passing.choose(compiler, stock, owner, levels=depth)
        stats = plans[n][owner]["step"]
        assert stats["fields"] == 3 and stats["copies"] == 0
    assert all(set(p)=={owner} and set(p[owner])=={"step"} for p in plans.values())
    bridge = "\nvoid profile(const size_t *data, size_t n, size_t *out) {\n"
    bridge += "    Array_0_usize src = {.len=n, .data=(size_t *)data};\n"
    bridge += "    S_Stats result = fn_scan(&src);\n"
    bridge += "".join(f"    out[{i}] = result.f_{field};\n" for i,field in enumerate(FIELDS))
    bridge += "}\n"
    raw = {n:s+bridge for n,s in out.items()}
    for n in MANUAL:
        raw[n] = (HERE/(n+".c")).read_text().replace('#include "profile_step.h"',
                                                       (HERE/"profile_step.h").read_text())
    for n, path in (("cpp","cpp.cpp"), ("rust","profile.rs"), ("goose","profile.goose")):
        raw[n] = (HERE/path).read_text()
    return raw, plans, sorted(["profile", *["fn_"+k for k in compiler.done]])


def run(wd, *cmd):
    p = sp.run(cmd, cwd=wd, capture_output=True, timeout=100)
    if p.returncode:
        raise RuntimeError(cmd, p.returncode, p.stderr[-2500:])
    return p.stdout.decode()


def flags(cc, san):
    opts = list(SAN if san else FAST)
    if san and cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        opts[:0] = ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
    return opts


def stats(root, name):
    symbols = run(root, "nm","-g","--defined-only",name)
    exports = sorted(line.split()[-1] for line in symbols.splitlines() if " T " in line)
    rows = run(root, "size","-A",name).splitlines()
    size = sum(int(r.split()[1]) for r in rows if r.startswith(".text"))
    assert size > 0
    return dict(exports=exports, text=size, object=digest((root/name).read_bytes()))


def compile_nova(root, cc, text, san=False):
    (root/"solution.c").write_text(text)
    start = monotonic_ns()
    run(root, cc,"-std=c11",*flags(cc,san),"-DNOVA_CAP=524288","-c","solution.c","-o","solution.o")
    ns = monotonic_ns()-start
    return stats(root, "solution.o"), ns


def build(root, cc, name, text, *, san=False, verify=False):
    compiler = {"gcc":"g++", "clang":"clang++"}[cc] if name=="cpp" else cc
    opts = flags(cc,san)
    objects = ["solution.o"]
    defines = []
    numeric = {}
    start = monotonic_ns()
    if name in NOVA:
        numeric, _ = compile_nova(root,cc,text,san)
    elif name=="rust":
        assert not san
        objects = ["solution.a"]
        (root/"solution.rs").write_text(text)
        run(root,"rustc","--edition=2021","-O","-C","target-cpu=native","--crate-type=staticlib",
            "solution.rs","-o","solution.a")
    elif name=="goose":
        (root/"solution.goose").write_text(text)
        run(root,"goose","--offline","--standalone","--header","go.h","-o","go.c","solution.goose")
        shutil.copyfile(HERE/"goose_adapter.c",root/"goose_adapter.c")
        run(root,cc,"-std=c11",*opts,"-c","go.c","-o","solution.o")
        run(root,cc,"-std=c11",*opts,"-c","goose_adapter.c","-o","adapter.o")
        objects.append("adapter.o")
        defines.append("-DGOOSE")
    else:
        ext, std = ("cpp","-std=c++20") if name=="cpp" else ("c","-std=c11")
        path = "solution."+ext
        (root/path).write_text(text)
        run(root,compiler,std,*opts,"-c",path,"-o","solution.o")
        numeric = stats(root, "solution.o")
    if verify:
        defines.append("-DVERIFY")
    shutil.copyfile(HERE/"driver.c",root/"driver.c")
    run(root,cc,"-std=c11",*opts,*defines,"-c","driver.c","-o","driver.o")
    if san:
        for obj in ["driver.o","solution.o"]:
            undefined = run(root,"nm","-u",obj)
            assert "__asan_report_" in undefined and "__ubsan_handle_" in undefined, (name, cc, obj)
    run(root,compiler,*([*opts,"-no-pie"] if san else []),"driver.o",*objects,
        "-lm","-ldl","-pthread","-o","exec")
    ns = monotonic_ns()-start
    data = (root/"exec").read_bytes()
    return dict(source=digest(text.encode()), sha=digest(data), bytes=len(data), build_ns=ns, **numeric)


def validate():
    raw, plans, exports = sources()
    assert fingerprints() == (HERE/"fingerprints.json").read_text()
    cases = [frame(t) for t in (*probes(),*inputs().values())]
    feed = b"".join(x for x,_ in cases)
    reply = b"".join((1).to_bytes(8,"little")+y for _,y in cases)
    for cc in CC:
        for n in ALL:
            for san in ((False,True) if n!="rust" else (False,)):
                with TemporaryDirectory() as work:
                    wd = Path(work)
                    data = build(wd, cc, n, raw[n], san=san, verify=True)
                    if n in NOVA and not san:
                        assert data["exports"] == exports
                    p = sp.run([wd/"exec"], input=feed, cwd=wd, capture_output=True, timeout=60, env=CHECK_ENV)
                    assert p.returncode==0 and not p.stderr, (n, cc, p.returncode, p.stderr[:1000])
                    assert p.stdout == reply, (cc,n,san,next((i for i,(a,b) in enumerate(zip(p.stdout,reply))
                                                              if a!=b),None),len(p.stdout))
                    row = dict(cc=cc,name=n,san=san,source=data["source"],cases=len(cases),reply=digest(reply))
                    if n in NOVA and not san:
                        row.update({k:data[k] for k in ("exports","text","object")})
                        row["plan"] = plans.get(n,{})
                    print(json.dumps(row,sort_keys=True),flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    validate()
