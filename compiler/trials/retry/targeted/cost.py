"""Private study of compiling a captured module three ways, without timing the linker."""
from argparse import ArgumentParser
from array import array
import csv
import json
import os
from pathlib import Path
import platform
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory
from time import monotonic_ns

from targeted import choose, emit as selected
from loop_bench import CC, HOME as LOOP_DIR, RETRY, TASKS, check_sources, stamp
from carry_calls import Compiler, emit, redirect, transform
from cards import digest
from check_native import driver_without_time
from check_targeted import old_steps
from native_loop import inputs, module, vector, wrapper
from truth import wallet


ARMS = ("stock", "owner", "targeted")
SEEDS = (29401, 29402)
FLAGS = ("-std=c11", "-O3", "-march=native", "-DNOVA_CAP=16384")
PARTS = ("probe", "short", "wide")
BLOCKS = range(6)
KEYS = [(t,cc,b) for t in TASKS for cc in CC for b in BLOCKS]
COLUMNS = "seed round group task cc block order position arm source object text emit_ns unit_ns".split()


def schedule(seed):
    """Three rotations per series. Balance positions within each (task,compiler) round."""
    base = ARMS if SEEDS.index(seed)==0 else ARMS[::-1]
    rng = Random(seed)
    for r in range(3):
        groups = KEYS.copy()
        rng.shuffle(groups)
        for group,(t,cc,b) in enumerate(groups):
            i = (r+b)%3
            order = base[i:]+base[:i]
            for j,name in enumerate(order):
                yield seed,r,group,t,cc,b,"+".join(order),j,name


def units(text, task):
    """Audit the three units from the same checked module before the first compile."""
    c = Compiler(text, opt_ranges=True)
    stock = c.build(library=True)
    full, plan = transform(c, stock, mode="owner")
    one, picks = choose(c, stock, task)
    assert set(plan)=={task,"simulate"} and set(picks)=={task}
    assert picks[task]==plan[task] and set(picks[task])=={"apply_event"}
    for k, body in c.done.items():
        expected = redirect(body, picks[k]) if k in picks else body
        assert one.count(expected)==1 and (k==task or expected==body)
    plain = c.done["simulate"]
    changed = redirect(plain, plan["simulate"])
    assert plain!=changed and full.count(changed)==1
    assert full.replace(changed, plain)==one
    bridge = "\n"+wrapper(task,True)
    exports = {"trial"} | {"fn_"+name for name in c.done}
    assert len(exports)==26
    return {arm:(code+bridge).encode() for arm,code in zip(ARMS,(stock,full,one))}, exports


def generate(task, text, bridge, name):
    """Fresh front end and C for an already resident Nova source."""
    if name=="targeted":
        code,_ = selected(text,task)
    else:
        code,_ = emit(text,mode="base" if name=="stock" else "owner")
    return (code+bridge).encode()


def archive_files(archive, texts, write=False):
    """Keep the original C units outside Git. Existing archives are only read."""
    known = check_sources()
    if write:
        archive.mkdir()
    raw, exports = {}, {}
    for (task,b), text in texts.items():
        units_by_arm, names = units(text,task)
        exports[task,b] = names
        for arm,c in units_by_arm.items():
            name = archive / f"{task}-{b}-{arm}.c"
            if arm!="targeted":
                assert all(digest(c)==known[task,cc,b,arm] for cc in CC)
            if write:
                name.write_bytes(c)
            raw[task,b,arm] = name.read_bytes()
            assert raw[task,b,arm] == c
    return raw, exports


def modules():
    files = inputs()
    return {(task,b):module(task,files[b]) for task in TASKS for b in BLOCKS}


def tool(root, *args, data=b""):
    p = sp.run(args,cwd=root,capture_output=True,timeout=120,input=data)
    if p.returncode or p.stderr:
        raise RuntimeError(args,p.returncode,p.stderr[:600])
    return p.stdout


def environment():
    return dict(cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                affinity=sorted(os.sched_getaffinity(0)), python=platform.python_version(),
                platform=platform.platform(), flags=list(FLAGS),
                revision=tool(RETRY,"git","rev-parse","HEAD").decode().strip(),
                tools={cc:tool(RETRY, cc,"--version").decode().splitlines()[0] for cc in CC})


def compile_object(root, cc, raw, *, timing=False):
    obj = root/"solution.o"
    obj.unlink(missing_ok=True)
    (root/"solution.c").write_bytes(raw)
    cmd = [cc,*FLAGS,"-c","solution.c","-o","solution.o"]
    start = monotonic_ns() if timing else 0
    p = sp.run(cmd,cwd=root,capture_output=True,timeout=120)
    duration = monotonic_ns()-start if timing else 0
    if p.returncode or p.stderr or p.stdout:
        raise RuntimeError(cmd,p.returncode,p.stdout[:300],p.stderr[:600])
    return digest(obj.read_bytes()), duration


SIM = """#include <stdio.h>
#include <stddef.h>
size_t fn_simulate(size_t, size_t, size_t);
int main(void) {
    const size_t seed[] = {0, 1, 1000, 1001, 2147483646};
    for (size_t i = 0; i < 5; ++i) {
        for (size_t n = 0; n <= 64; ++n) {
            size_t words[19];
            for (size_t j = 0; j < 18; ++j) words[j] = fn_simulate(seed[i],n,j);
            words[18] = fn_simulate(seed[i],n,99);
            if (fwrite(words, sizeof(size_t), 19, stdout) != 19) return 1;
        }
    }
}
"""


def sim_expected(b):
    words = array("Q")
    for seed in (0,1,1000,1001,2147483646):
        for count in range(65):
            words.extend(wallet(seed%1001,old_steps(seed,count),b)[:18])
            words.append(1)
    return words.tobytes()


def caller(root,cc):
    (root/"driver.c").write_text(driver_without_time())
    (root/"simulate.c").write_text(SIM)
    tool(root,cc,*FLAGS,"-DWALLET","-c","driver.c","-o","driver.o")
    tool(root,cc,*FLAGS,"-c","simulate.c","-o","simulate.o")


def verify_object(root,cc,raw,names,fixtures,sim):
    obj,_ = compile_object(root,cc,raw)
    nm = tool(root,"nm","-g","--defined-only","solution.o").decode()
    public = {row.split()[-1] for row in nm.splitlines() if " T " in row}
    assert public==names
    sections = tool(root,"size","-A","solution.o").decode().splitlines()
    text = sum(int(s.split()[1]) for s in sections if s.startswith(".text"))
    assert text>0
    answers = {}
    tool(root,cc,"driver.o","solution.o","-o","trial","-lm","-ldl","-pthread")
    for part,(data,expected) in fixtures.items():
        result = tool(root,"./trial",data=data)
        assert result==(1).to_bytes(8,"little")+expected
        answers[part] = digest(expected)
    tool(root,cc,"simulate.o","solution.o","-o","simulate","-lm","-ldl","-pthread")
    result = tool(root,"./simulate")
    assert result==sim
    return dict(source=digest(raw), object=obj, bytes=(root/"solution.o").stat().st_size,
                text=text, exports=digest("\n".join(sorted(public)).encode()), public=len(public),
                **answers, simulate=digest(sim))


def prepare(vectors, archive, folder):
    raw,names = archive_files(archive,modules(),write=True)
    folder.mkdir()
    (folder/"environment.json").write_text(json.dumps(environment(),indent=1,sort_keys=True)+"\n")
    with TemporaryDirectory() as work, (folder/"checked.jsonl").open("x") as log:
        root = Path(work)
        for cc in CC:
            caller(root,cc)
            for task in TASKS:
                for b in BLOCKS:
                    fixtures = {part:vector(task,vectors,part,b) for part in PARTS}
                    sim = sim_expected(b)
                    for arm in ARMS:
                        info = verify_object(root,cc,raw[task,b,arm],names[task,b],fixtures,sim)
                        row = dict(task=task,cc=cc,block=b,arm=arm,**info)
                        print(json.dumps(row,sort_keys=True),file=log,flush=True)
                    print("checked",cc,task,b,flush=True)
    checks(folder,raw)


def checks(folder,units=None):
    rows = [json.loads(row) for row in (folder/"checked.jsonl").read_text().splitlines()]
    result, sources, symbols = {}, {}, {}
    archive = check_sources()
    known = {}
    for line in (LOOP_DIR/"checked.jsonl").read_text().splitlines():
        b,t,_,_,_,_,_,replies = json.loads(line)
        assert replies==known.setdefault((t,b),replies)
    sim = {b:digest(sim_expected(b)) for b in BLOCKS}
    for row in rows:
        t, cc, b, name = (row[k] for k in ("task","cc","block","arm"))
        key = t, cc, b, name
        assert key not in result and row["text"]>0 and row["bytes"]>=row["text"]
        assert row["public"]==26 and symbols.setdefault(t,row["exports"])==row["exports"]
        assert sources.setdefault((t,b,name),row["source"])==row["source"]
        if units is not None:
            assert digest(units[t,b,name])==row["source"]
        if name != "targeted":
            assert row["source"]==archive[key]
        for k in ("source","object","exports"):
            assert len(row[k])==64 and len(bytes.fromhex(row[k]))==32
        assert [row[k] for k in PARTS]==known[t,b] and row["simulate"]==sim[b]
        result[key] = row
    assert set(result)=={(*k,n) for k in KEYS for n in ARMS}
    return result


def measure(archive, folder, runs):
    meta = environment()
    control = json.loads((folder/"environment.json").read_text())
    assert meta["affinity"]==[0]
    for k in ("cpu","tools","flags","python"):
        assert meta[k]==control[k]
    texts = modules()
    raw,_ = archive_files(archive,texts)
    tested = checks(folder,raw)
    bridges = {t:"\n"+wrapper(t,True) for t in TASKS}
    for (t,b,arm),c in raw.items():
        assert generate(t,texts[t,b],bridges[t],arm)==c
    runs.mkdir()
    meta["start"]=stamp()
    for seed in SEEDS:
        print(stamp(),seed,"start",flush=True)
        with TemporaryDirectory() as work,(runs/f"times-{seed}.csv").open("x",newline="") as out:
            root = Path(work)
            w = csv.writer(out,lineterminator="\n")
            w.writerow(COLUMNS)
            for key in schedule(seed):
                _,r,i,t,cc,b,_,pos,n = key
                if i==0 and pos==0:
                    print(stamp(),seed,r,flush=True)
                text,bridge = texts[t,b], bridges[t]
                start = monotonic_ns()
                generated = generate(t,text,bridge,n)
                emit_ns = monotonic_ns()-start
                unit = raw[t,b,n]
                assert generated==unit
                obj,unit_ns = compile_object(root,cc,unit,timing=True)
                reference = tested[t,cc,b,n]
                assert obj==reference["object"] and min(emit_ns,unit_ns)>0
                w.writerow([*key,reference["source"],obj,reference["text"],emit_ns,unit_ns])
                out.flush()
    meta["end"]=stamp()
    (runs/"environment.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    p = ArgumentParser()
    commands = p.add_subparsers(dest="command",required=True)
    for command,fields in (("prepare","vectors archive checks"),("measure","archive checks runs"),
                           ("restore","archive checks")):
        sub = commands.add_parser(command)
        for key in fields.split():
            sub.add_argument(key,type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.command=="prepare":
        prepare(args.vectors,args.archive,args.checks)
    elif args.command=="measure":
        measure(args.archive,args.checks,args.runs)
    else:
        raw,_ = archive_files(args.archive,modules(),write=True)
        print("checked",len(checks(args.checks,raw)),"source hashes")
