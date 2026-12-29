"""Instrument the B4 compiler itself. The emitted program has separate runtime checks."""
from argparse import ArgumentParser
import os
from pathlib import Path

import subprocess as sp
from tempfile import TemporaryDirectory

from array_limits import exercise, invoke
from check_split_diag import prepare
from series_replay import HERE, TAGS
from verify import SAN
import receiver_check

SOURCE=r"""
source "./$1_sources.sh"
"$1_sources" "$2"
source ./array_sources.sh
array_sources "$2" "$1"
cp native_check_driver.c series_check.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h c11.sh "$2/"
if [[ $3 == 1 ]]; then
    source ./split_sources.sh
    split_sources "$2"
    source ./check_split_sources.sh
    check_split_sources "$2" split
fi
"""


def compile_kit(root,kit,tag,split):
    profile,cc=tag.split("-")
    root.mkdir()
    sp.run(["bash","-euc",SOURCE,"source",profile,root,str(int(split))],cwd=HERE,check=True)
    flags=["-std=c11","-O1","-pedantic-errors",*SAN]
    if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags+=["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
    prefix=(root/"prefix.h").read_bytes()
    assert prefix==(kit/"prefix.h").read_bytes()
    for module,targets in [
        ("check",[("check","native_check_driver.c",[]),
                  ("check-series","series_check.c",["-DB4_LOCAL_SCRATCH","-DB4_BRIEF"])]),
        ("generator",[("emit","emit_driver.c",["-DEMIT_MODE=13","-DEMIT_RECORDS=1","-fPIC"])])]:
        src=(root/(module+".nova")).read_bytes()
        body=invoke([kit/"emit","--diagnostics=json"],src)
        assert body
        (root/"lexer.c").write_bytes(prefix+body)
        for out,driver,args in targets:
            obj=root/(out+".o")
            sp.run([cc,*flags,*args,"-c",driver,"-o",obj],cwd=root,check=True,timeout=300)
            refs=sp.check_output(["nm","-u",obj])
            assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs
            sp.run([cc,*flags,"-no-pie",obj,"-o",out],cwd=root,check=True,timeout=120)
    for module in ("check","generator"):
        src=(root/(module+".nova")).read_bytes()
        assert not invoke([root/"check"],src)
        assert invoke([root/"emit","--diagnostics=json"],src)==invoke([kit/"emit"],src)


def audit(tmp,kit,tag,split,control):
    os.environ.update(ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",UBSAN_OPTIONS="halt_on_error=1")
    root=tmp/"instrumented"
    compile_kit(root,kit,tag,split)
    exercise(root)
    examples=tmp/"examples"
    examples.mkdir()
    for name in ("examples/v01/scores","versus_c/llvm01/owner","versus_c/llvm01/resize","versus_c/llvm01/stack_loop"):
        raw=(HERE.parent/(name+".nova")).read_bytes()
        assert not invoke([root/"check"],raw)
        assert invoke([root/"emit"],raw)==invoke([kit/"emit"],raw)
    receiver_check.audit(root,examples)
    oracle=tmp/"oracle"
    errors=prepare(oracle,control/"check")
    assert len(errors)==1037
    names=list(errors)
    for i in range(0,len(names),16):
        keys=names[i:i+16]
        assert invoke([root/"check-series",*(oracle/k for k in keys)],b"")==b"".join(errors[k] or b"0\n" for k in keys)
        for k in keys:
            raw=(oracle/k).read_bytes()
            assert not invoke([root/"check"],raw,errors[k])
            body=invoke([root/"emit","--diagnostics=json"],raw,errors[k])
            assert body==invoke([kit/"emit","--diagnostics=json"],raw,errors[k])
    print("verified",tag,"split",split,"sanitized",3,"diagnostics",len(names),"leaks on")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("old",type=Path)
    p.add_argument("new",type=Path)
    p.add_argument("tag",choices=TAGS)
    p.add_argument("--split",action="store_true")
    args=p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    name=args.tag+("-e1c1p0" if args.split else "")
    with TemporaryDirectory() as work:
        audit(Path(work),args.new.resolve()/name,args.tag,args.split,args.old.resolve()/args.tag)
