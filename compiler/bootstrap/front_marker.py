"""Enumerate tiny binding tables, all prefix lengths and the input limit."""
from argparse import ArgumentParser
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_order import digest
from front_audit import SAVED, TAGS, invocation
from loan_kits import manifest
import json
from verify import SAN

CLIENT = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>

static size_t test(size_t *data, size_t n) {
    Array_0_usize targets = {.len=n,.data=data};
    size_t before[6];
    if (n && n<=6) memcpy(before,data,n*sizeof(size_t));
    size_t bound = fn_first_forward(&targets);
    assert(bound<=n && targets.data==data && targets.len==n);
    if (n && n<=6) assert(!memcmp(before,data,n*sizeof(size_t)));
    return bound;
}

int main(void) {
    size_t cells[6], total=0, prefixes=0;
    for (size_t n=0;n<=6;n++) {
        size_t limit=1;
        for (size_t i=0;i<n;i++) limit*=n+1;
        for (size_t code=0;code<limit;code++) {
            size_t q=code;
            for (size_t i=0;i<n;i++) { cells[i]=q%(n+1); q/=n+1; }
            size_t bound=test(n ? cells : NULL,n);
            total++;
            for (size_t k=0;k<=n;k++) {
                int ok=1;
                for (size_t i=0;i<k;i++) {
                    if (cells[i] && cells[i]-1>i) ok=0;
                }
                assert((k<=bound)==ok);
                prefixes++;
            }
        }
    }
    static size_t large[131072];
    large[131071]=131072;
    assert(test(large,131072)==131072);
    large[131070]=131072;
    assert(test(large,131072)==131070);
    large[0]=131072;
    assert(test(large,131072)==0);
    printf("%zu %zu 3\n",total,prefixes);
}
"""


def probe(stock, prefix):
    raw = (Path(__file__).parent/"first_forward.nova").read_bytes()
    total = sum((n+1)**n for n in range(7))
    checks = sum((n+1)**(n+1) for n in range(7))
    expected = f"{total} {checks} 3\n".encode()
    seen = {}
    for folder,label in ((stock,"stock"),(prefix,"prefix")):
        tools=json.loads((SAVED/(label+".json")).read_text())["tools"]
        for tag in TAGS:
            kit = folder/tag
            assert manifest(kit)=={k:v for k,v in tools[tag].items() if k!="trace"}
            status,body,err = invocation(kit/"emit",raw)
            assert not status and body and not err
            profile,cc=tag.split("-")
            code=(kit/"prefix.h").read_bytes()+body+CLIENT.encode()
            assert seen.setdefault(profile,code)==code
            with TemporaryDirectory() as work:
                tmp=Path(work)
                (tmp/"client.c").write_bytes(code)
                flags=list(SAN)
                if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags+=["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
                sp.run([cc,"-std=c11","-O1",*flags,"-no-pie","client.c","-o","run"],
                       cwd=tmp,check=True,timeout=60)
                refs=sp.check_output(["nm","run"],cwd=tmp)
                assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs
                result=sp.run([tmp/"run"],cwd=tmp,timeout=30,capture_output=True,
                              env=dict(os.environ,ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                                       UBSAN_OPTIONS="halt_on_error=1"))
                assert (result.returncode,result.stdout,result.stderr)==(0,expected,b"")
            print(label,tag,digest(code),expected.decode().strip())


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("stock",type=Path)
    p.add_argument("prefix",type=Path)
    opt=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    probe(opt.stock,opt.prefix)
