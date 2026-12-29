"""One mutable slice export, plus checked frame finalization inside the timed interval."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import usize_compact as u
import runtime
from versus_c.residue.series import Case, Study

HERE = Path(__file__).resolve().parent
SEEDS = {"first":28241, "repeat":28242}
ZIG = {"safe":"ReleaseSafe", "fast":"ReleaseFast"}
ZFLAGS = ["-fPIC","-fstrip","-fllvm"]
BFLAGS = ["--release","--emit","staticlib","--emit-header","out.h","-o","libfilters.a"]
BLOOD = (HERE/"usize_filter.blood").read_text()
ZIG_SRC = (HERE/"usize_filter.zig").read_text()
PACKAGE = (HERE/"usize_package.blood").read_bytes()
CHECK = (HERE/"usize_foreign_check.c").read_bytes()
APPS = (*ZIG,"blood")
MODES = ("c","owner",*APPS)
PAIRS = (("c","c"),("c","owner"),*((a,b) for a in ("c","owner") for b in APPS))
OWNER = "d8edef183ffdf7915d75264d0113431d525f08665dba45f13af3067876c34773"
ADAPTER = """
#ifdef BLOOD
#include "out.h"
#else
extern size_t filter_words(size_t *, size_t);
#endif
static inline size_t run(Array_0_usize *a) {
    size_t kept=filter_words(a->data,a->len);
#ifdef BLOOD
    if (blood_last_trap_code()) abort();
#endif
    return finish(a,kept);
}
"""


def driver():
    text=u.DRIVER.decode()
    text=u.change(text,"#ifdef GOOSE\nstatic inline size_t run(",
                  "#ifdef FOREIGN\n"+ADAPTER+"#elif defined(GOOSE)\nstatic inline size_t run(")
    text=u.change(text,"    goose_init(argc, argv);",
                  "    goose_init(argc, argv);\n#elif defined(BLOOD)\n    if (blood_thread_enter()) abort();")
    text=u.change(text,"    goose_exit();","    goose_exit();\n#elif defined(BLOOD)\n    blood_thread_leave();")
    return text.encode()


DRIVER = driver()


def digest(raw):
    return sha256(raw).hexdigest()


def source(mode):
    if mode=="blood":
        return BLOOD
    return ZIG_SRC if mode in ZIG else u.source(mode)


def build_foreign(folder, kernel):
    mode=kernel.mode
    folder.mkdir()
    flags=["gcc","-O2","-fPIC","-std=c11","-pedantic-errors","-DFOREIGN"]
    libs=["-lm","-ldl","-pthread"]

    def run(*cmd):
        sp.run(cmd,check=True,cwd=folder,timeout=240,stdout=sp.DEVNULL,
               env=dict(os.environ,BLOOD_CACHE_DIR=str(folder.parent/"cache")))

    (folder/"driver.c").write_bytes(DRIVER)
    (folder/"boundary.c").write_bytes(CHECK)
    if mode=="blood":
        run("git","init","-q")
        (folder/"package.blood").write_bytes(PACKAGE)
        (folder/"lib.blood").write_text(kernel.text)
        run("blood","check")
        flags.append("-DBLOOD")
        obj="libfilters.a"
        cmd=["blood","build","filters",*BFLAGS]
    else:
        (folder/"work.zig").write_text(kernel.text)
        obj="work.o"
        cmd=["zig","build-obj","work.zig","-O",ZIG[mode],*ZFLAGS,"-femit-bin=work.o"]
        if mode=="safe":
            cmd.append("-fcompiler-rt")
    start=perf_counter_ns()
    run(*cmd)
    run(*flags,"driver.c",obj,*libs,"-o","app")
    elapsed=perf_counter_ns()-start
    exe=folder/"app"
    body=runtime.disassembly(exe,"filter_words")
    main=runtime.disassembly(exe,"main")
    assert "<filter_words>" in main
    run(*flags,"boundary.c",obj,*libs,"-o","boundary")
    run("./boundary")
    if mode=="blood":
        assert "<blood_last_trap_code>" in main
        assert b"extern uint64_t filter_words(uint64_t *data_ptr, size_t data_len);" in (folder/"out.h").read_bytes()
        # Force the status channel to report failure after a valid all-zero result.
        (folder/"status.c").write_text("#include <stdint.h>\nint32_t __wrap_blood_last_trap_code(void){return 4;}\n")
        run(*flags,"driver.c","status.c","-Wl,--wrap=blood_last_trap_code",obj,*libs,"-o","status")
        p=sp.run(["./status","1","1","check"],cwd=folder,input=bytes(8),capture_output=True,timeout=15)
        assert (p.returncode,p.stdout,p.stderr)==(-signal.SIGABRT,b"",b"")
    return dict(tool="gcc",mode=mode,ns=elapsed,size=exe.stat().st_size,source=digest(kernel.text.encode()),
                payload=digest(kernel.text.encode()),obj=digest((folder/obj).read_bytes()),
                binary=digest(exe.read_bytes()),symbol="filter_words",assembly=digest(body.encode()))


def check(kit):
    root=u.compact.HERE.parents[1]/"bootstrap"
    manifest=json.loads((root/"array-change/matrix.json").read_text())["owner-gcc"]["e0c0p0"]
    assert all([len((kit/n).read_bytes()),digest((kit/n).read_bytes())]==manifest[n]
               for n in ("prefix.h","c11.sh","emit","SHA256SUMS"))
    assert digest(u.Kernel(u.NOVA,"owner",kit).generate().encode())==OWNER


class Foreign(Study):
    invoke=staticmethod(u.invoke)

    def metadata(self,cpu):
        env=runtime.environment(cpu)
        env["versions"]["gcc"]=sp.check_output(["gcc","--version"],text=True).splitlines()[0]
        env["versions"]["zig"]=sp.check_output(["zig","version"],text=True).strip()
        env["versions"]["blood"]=sp.check_output(["blood","--version"],text=True).strip()
        assert env["versions"]["zig"]=="0.17.1" and env["versions"]["blood"].startswith("blood 0.0.26 ")
        env.update(seed=self.seed,rounds=self.rounds,driver=digest(DRIVER),owner=OWNER,
                   host="gcc",flags=runtime.FLAGS,zig=ZIG,zflags=ZFLAGS,safe_extra="-fcompiler-rt",
                   blood=BFLAGS,package=digest(PACKAGE),check=digest(CHECK))
        return env

    def prepare(self,tmp):
        paths,builds,cache={},{},{}
        for key,k in self.programs():
            name,tool,mode=key
            actual="gcc" if mode in APPS else tool
            if (actual,mode) not in cache:
                folder=tmp/(actual+"-"+mode)
                if mode in APPS:
                    row=build_foreign(folder,k)
                else:
                    row=runtime.build(folder,tool,k,False,DRIVER)
                cache[actual,mode]=row,folder/"app"
                u.verify(folder/"app",k)
                u.faults(folder/"app",k)
            row,exe=cache[actual,mode]
            for xs,ys,_ in self.cases[name].samples.values():
                assert u.check(exe,xs,2)[0]==ys
            paths[key]=exe
            builds[key]=dict(case=name,**row)
            builds[key]["tool"]=tool
        assert len(cache)==7
        return paths,list(builds.values())

    def replay(self,root):
        env=json.loads((root/"env.json").read_text())
        assert (env["seed"],env["rounds"],env["driver"])==(self.seed,self.rounds,digest(DRIVER))
        assert env["owner"]==OWNER and env["host"]=="gcc" and env["flags"]==runtime.FLAGS
        assert env["zig"]==ZIG and env["zflags"]==ZFLAGS and env["safe_extra"]=="-fcompiler-rt"
        assert env["blood"]==BFLAGS and env["package"]==digest(PACKAGE) and env["check"]==digest(CHECK)
        assert env["versions"]["zig"]=="0.17.1" and env["versions"]["blood"].startswith("blood 0.0.26 ")
        assert runtime.read(root/"inputs.csv")==[{k:str(v) for k,v in r.items()} for r in self.inputs()]
        cache={}
        for row,(key,kernel) in zip(runtime.read(root/"builds.csv"),self.programs(),strict=True):
            assert (row["case"], row["tool"], row["mode"])==key
            assert row["source"]==digest(kernel.text.encode())
            assert row["payload"]==(OWNER if kernel.mode=="owner" else row["source"])
            assert min(int(row[k]) for k in ("ns","size"))>0
            k=("gcc" if kernel.mode in APPS else row["tool"],row["mode"])
            data={n:v for n,v in row.items() if n not in ("case","tool")}
            assert cache.setdefault(k,data)==data
        groups={}
        for row,plan in zip(runtime.read(root/"timing.csv"),self.schedule(),strict=True):
            assert all(row[k]==str(v) for k,v in plan.items())
            x,y,p,q=[int(row[k]) for k in ("ns_a","ns_b","peak_a","peak_b")]
            assert min(x,y,p,q)>0
            key=tuple(row[k] for k in ("case","tool","order","a","b"))
            groups.setdefault(key,[]).append((x,y,plan["flip"],p,q))
        assert len(groups)==432
        assert all(len(rows)==32 and sum(r[2] for r in rows)==16 for rows in groups.values())
        return groups


def study(seed,kit=None):
    kernels={m:u.Kernel(source(m),m,kit) for m in MODES}
    cases={name:Case(kernels,dict(u.samples(f,seed)),PAIRS,u.verify) for name,f in u.TASKS.items()}
    return Foreign(cases,seed,32,DRIVER)


def summarize(root,seed,details=False):
    hashes=json.loads((root/"hashes.json").read_text())
    assert set(hashes)=={"env.json","inputs.csv","builds.csv","timing.csv"}
    for name,value in hashes.items():
        assert name in ("env.json","inputs.csv","builds.csv","timing.csv")
        assert digest((root/name).read_bytes())==value
    data=study(seed)
    groups=data.replay(root)
    if details:
        print("task cc layout a b p25 median p75 AB BA maxKiB")
    summary={}
    clusters={}
    for key,rows in groups.items():
        name,cc,order,a,b=key
        first,mid,last=quantiles([y/x for x,y,*_ in rows],method="inclusive")
        _,_,_,ba,ab=runtime.ratios(rows)
        peak=max(q for x,y,f,p,q in rows)
        assert peak>0
        if details:
            print(*key,*(f"{v:.6f}" for v in (first,mid,last,ab,ba)),peak)
        summary.setdefault((cc,a,b),[]).append((mid,peak,ab,ba))
        group=(name,order.split("-",1)[0])
        clusters.setdefault((cc,a,b),{}).setdefault(group,[]).append(mid<=1.10 and peak<=32768)
    print("pairs",seed,sum(map(len,groups.values())))
    for key,rows in sorted(summary.items()):
        assert len(rows)==27
        mids,peaks,ab,ba=zip(*rows)
        ok=sum(v<=1.10 and peak<=32768 for v,peak,_,_ in rows)
        noise=sum(not .95<=v<=1.05 for v in mids) if key[1]==key[2] else "-"
        cells=clusters[key]
        assert len(cells)==9 and all(len(v)==3 for v in cells.values())
        passed=sum(all(v) for v in cells.values())
        print(seed,*key,"median/min/max",*(f"{v:.5f}" for v in (median(mids),min(mids),max(mids))),
              "peak",max(peaks),"cells",ok,"groups",passed,"noise",noise)


def run(root,kit,seed,record):
    check(kit)
    data=study(seed,kit)
    data.metadata(min(os.sched_getaffinity(0)))
    with TemporaryDirectory() as work:
        paths,builds=data.prepare(Path(work))
        print("verified exports, guards, status and frames",seed,flush=True)
        if record:
            assert len(os.sched_getaffinity(0))==1
            data.run(root,paths,builds)
            stamps={n:digest((root/n).read_bytes()) for n in ("env.json","inputs.csv","builds.csv","timing.csv")}
            (root/"hashes.json").write_text(json.dumps(stamps,indent=2)+"\n")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--new",type=Path)
    mode.add_argument("--parent",type=Path,default=HERE/"usize-foreign")
    p.add_argument("--kit",type=Path)
    p.add_argument("--details",action="store_true")
    args=p.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if not __debug__ or bool(args.check or args.new)!=bool(args.kit):
        p.error("use Python without -O and supply --kit only with --check or --new")
    if args.new:
        args.new.mkdir()
    for name,seed in SEEDS.items():
        folder=(args.new or args.parent)/name
        if args.kit:
            run(folder,args.kit.resolve(),seed,bool(args.new))
        if not args.check:
            summarize(folder,seed,args.details)
