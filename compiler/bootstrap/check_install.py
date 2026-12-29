"""Install every B4 combination. Compare both independent archives and both recent checkers."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from check_split import TAGS, verify
from check_split_verify import history
from column_install import executable, controls, compare
from native_time import stamp
from series_install import HERE, SOURCES, TOOLS, contents, digest

CC = r"""#!/usr/bin/env bash
set -euo pipefail
case "${!#}" in
    kit/check)
        cp lexer.c check.nova native_check_driver.c "$TRACE/"
        if [[ -f phase-pair.nova ]]; then cp phase-pair.nova "$TRACE/"; fi
        ;;
    kit/check-series)
        cmp lexer.c "$TRACE/lexer.c"
        cp lexer.c "$TRACE/series.c"
        ;;
esac
exec "$REAL" "$@"
"""


def archived(tag, split):
    variants = []
    for run in ("first","repeat"):
        file = HERE/"check-split-cost"/run/"manifest.json"
        entry = json.loads(file.read_text())["builds"][tag]["b" if split else "a"]
        del entry["build_ns"]
        variants.append(entry)
    assert variants[0]==variants[1]
    return variants[0]


def target(kits,tag,steps,series,split):
    """Use the archived emit and replace only the requested checksums."""
    manifest,permissions=controls(kits,*tag.split("-"),steps,series)
    origin=archived(tag,False)
    desired=archived(tag,split)
    assert desired["kit_sha256"]==origin["kit_sha256"]==digest(kits/tag/"SHA256SUMS")
    for name in ("check","check-series") if series else ("check",):
        old=(origin[name][1]+"  "+name+"\n").encode()
        new=(desired[name][1]+"  "+name+"\n").encode()
        assert manifest.count(old)==1
        manifest=manifest.replace(old,new)
    return manifest,permissions


def options(steps, series, pack, split):
    keys = ("--split-steps","--with-series","--pack-columns","--split-check")
    return [k for k,enabled in zip(keys,(steps,series,pack,split),strict=True) if enabled]


def install(index, task, base, kits, reference, tools):
    tag,steps,series,pack,split=task
    profile,cc=tag.split("-")
    folder=base/str(index)
    folder.mkdir()
    src=folder/"sources"
    src.mkdir()
    shutil.copyfile(HERE.parent/"runtime01.h",folder/"runtime01.h")
    for pattern in [*SOURCES.split(),"split_body.c","column_pack.sh"]:
        for f in HERE.glob(pattern):
            if ((not series and f.name=="series_check.c") or
                (not pack and f.name=="column_pack.sh") or
                (not split and f.name=="check_split_sources.sh") or
                (not (steps or split) and f.name in ("split_sources.sh","split_body.c"))):
                continue
            shutil.copyfile(f,src/f.name)
    mode="b" if split else "a"
    ref=reference/tag/mode
    expected=target(kits,tag,steps,series,split)
    trace=folder/"trace"
    trace.mkdir()
    env=dict(PATH=str(tools),LC_ALL="C",TRACE=str(trace),REAL=shutil.which(cc))
    opts=options(*task[1:])
    dest=folder/"temporary"
    cmd=["bash",src/"build_b4.sh",*opts,"--cc",cc,"--profile",profile,
         "--seed",kits/tag/"emit",dest]
    p=sp.run(cmd,cwd=folder,env=env,capture_output=True,timeout=420)
    assert (p.returncode,p.stdout,p.stderr)==(0,b"",b""),(task,p)
    assert not list(folder.glob(".nova-b4.*"))
    control=archived(tag,split)
    for name in ("native_check_driver.c","check.nova"):
        data=(trace/name).read_bytes()
        assert data==(ref/name).read_bytes() and stamp(data)==control[name]
    lexer=(trace/"lexer.c").read_bytes()
    prefix=(kits/tag/"prefix.h").read_bytes()
    assert lexer.startswith(prefix) and stamp(lexer[len(prefix):])==control["body.c"]
    assert lexer==(ref/"lexer.c").read_bytes()
    assert (trace/"series.c").exists()==series
    if steps or split:
        pair=(trace/"phase-pair.nova").read_bytes()
        assert pair==(reference/tag/"b/phase-pair.nova").read_bytes()
    for name in ("check","check-series") if series else ("check",):
        sp.run(["cmp",dest/name,ref/name],check=True)
    kit=folder/"installed"
    emit,manifest=compare(dest,kit,expected)
    return dict(tag=tag,options=opts,emit=emit,manifest=manifest)


def verify_negative(kits, installed, folder):
    for tag in TAGS:
        for mode in "ab":
            kit=installed/tag/mode
            opts=["--split-check"] if mode=="a" else []
            dest=folder/"must not appear"
            p=sp.run(["bash",HERE/"build_series_check.sh",*opts,"--local","--brief",
                      "--cc",tag.split("-")[1],kit,dest],capture_output=True,timeout=90)
            assert p.returncode==1 and not dest.exists() and not p.stdout and b"differ" in p.stderr,p
            assert not list(folder.glob(".nova-series.*"))
    bad=folder/"altered"
    shutil.copytree(installed/TAGS[0]/"b",bad)
    with (bad/"check").open("ab") as stream:
        stream.write(b"x")
    fields=["emit","check","prefix.h","c11.sh","check-series"]
    (bad/"SHA256SUMS").write_bytes(sp.check_output(["sha256sum",*fields],cwd=bad))
    contents(bad)
    try:
        compare(bad,folder/"copied",target(kits,TAGS[0],True,True,True))
    except AssertionError:
        pass
    else:
        raise AssertionError("altered file with recomputed manifest was accepted")


def audit(root,kits,reference,jobs,output):
    tools=root/"bin"
    tools.mkdir()
    for tool in TOOLS.split():
        if tool in ("gcc","clang"):
            executable(tools/tool,CC)
        else:
            (tools/tool).symlink_to(shutil.which(tool))
    assert not any(shutil.which(x,path=str(tools)) for x in ("git","python","python3"))
    for tag in TAGS:
        for mode in "ab":
            verify(reference/tag/mode,kits/tag,mode)
    tasks=list(product(TAGS,(False,True),(False,True),(False,True),(False,True)))
    before={tag:contents(kits/tag) for tag in TAGS}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures=[pool.submit(install,i,task,root,kits,reference,tools) for i,task in enumerate(tasks)]
        rows=[]
        for i,future in enumerate(futures):
            try:
                rows.append(future.result())
            except BaseException:
                for remaining in futures:
                    remaining.cancel()
                raise
            print(i, tasks[i], rows[-1]["manifest"],flush=True)
    assert before=={tag:contents(kits/tag) for tag in TAGS}
    installed=root/"all"
    installed.mkdir()
    for tag in TAGS:
        for split,mode in enumerate("ab"):
            index=tasks.index((tag,True,True,True,bool(split)))
            shutil.copytree(root/str(index)/"installed",installed/tag/mode)
    verify_negative(kits,installed,root)
    work=root/"replay"
    work.mkdir()
    history(installed,work)
    if output:
        with output.open("x") as stream:
            json.dump(rows,stream,indent=1)
            stream.write("\n")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("kits",type=Path)
    p.add_argument("reference",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    p.add_argument("--new",type=Path)
    args=p.parse_args()
    if not __debug__ or args.jobs<1 or (args.new and args.new.exists()):
        p.error("keep assertions, positive jobs, fresh output file")
    with TemporaryDirectory() as work:
        audit(Path(work),args.kits.resolve(),args.reference.resolve(),args.jobs,args.new)
