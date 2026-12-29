"""Cross-check Wallet artifacts with and without selective inlining, no clock."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from native_loop import TASKS, inputs, source, vector
from cards import digest
from wallet_lab import CHECK_ENV, RETRY, SAN, FAST

ARMS = ("inplace","value","stock","owner")


def driver_without_time():
    c = (RETRY / "driver.c").read_text()
    c = c[:c.index("static uint64_t now")] + c[c.index("int main("):]
    c = c.replace("uint64_t begin = now();","")
    c = c.replace("uint64_t elapsed = now() - begin;", "uint64_t elapsed = 1;")
    assert "now(" not in c
    return c


def compile_one(root, c, cc, san):
    def run(*cmd):
        p = sp.run(cmd, cwd=root, capture_output=True, timeout=60)
        if p.returncode:
            raise RuntimeError(cmd, p.returncode, p.stderr[:500])
        return p.stdout
    (root/"code.c").write_text(c)
    flags = ["-std=c11","-DNOVA_CAP=16384",*(SAN if san else FAST)]
    run(cc,*flags,"-c","code.c","-o","code.o")
    run(cc,*flags,"-DWALLET","-c","driver.c","-o","driver.o")
    run(cc,*([*SAN,"-no-pie"] if san else []),"driver.o","code.o","-o","run")
    if san:
        syms = run("nm","-u","code.o")
        assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms
    return root / "run"


def check(files, vectors, blocks):
    with TemporaryDirectory() as work:
        root=Path(work)
        (root/"driver.c").write_text(driver_without_time())
        for block in blocks:
            for task in TASKS:
                examples = [vector(task,vectors,part,block) for part in ("probe","short","wide")]
                for name in ARMS:
                    c, plan=source(task,files,block,name)
                    for cc,san in (("gcc",False),("clang",False),("gcc",True)):
                        exe=compile_one(root,c,cc,san)
                        for data,expected in examples:
                            result = sp.run([exe],input=data,capture_output=True,timeout=30,env=CHECK_ENV)
                            assert result.returncode==0 and not result.stderr, result.stderr[:300]
                            assert result.stdout==(1).to_bytes(8,"little")+expected
                        row=[block,task,name,cc,san,digest(c.encode()),plan,
                             [digest(reply) for _,reply in examples]]
                        print(json.dumps(row),flush=True)


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("vectors",type=Path)
    p.add_argument("blocks",type=int,nargs="*")
    args=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    check(inputs(),args.vectors,args.blocks or range(6))
