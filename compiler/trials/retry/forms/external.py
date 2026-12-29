"""One external C caller for all variants, no LTO and no timing. Run from forms."""
from pathlib import Path
import re
import subprocess as sp
from array import array
from tempfile import TemporaryDirectory
from wallet_lab import ARMS, inputs, nova_source
from truth import FIELDS,wallet

CASES=[(0,0),(1,1),(991,64),(2147483646,512),(500,64),(0,64)]
EVENTS=[(8,100),(11,50),(6,3),(11,40),(6,5),(9,1),(8,99),(11,11),(0,31),(11,88),(11,1),(7,1)]
def sigs(text):
    return [s[:-2]+';' for s in text.splitlines() if re.fullmatch(r'\w+ fn_\w+\(.*\) \{',s)]

def caller(decls):
    return """
#include <stdio.h>
#include <stddef.h>
#include <stdbool.h>
typedef struct {"""+" ".join(f"size_t f_{k};" for k in FIELDS)+"""} S_Wallet;
_Static_assert(sizeof(S_Wallet) == sizeof(size_t)*23, "layout");
"""+"\n".join(decls)+"""
static void word(size_t v){ fwrite(&v,sizeof(v),1,stdout); }
int main(void){
   S_Wallet w=fn_start(510);
   size_t events[][2]={"""+",".join("{%d,%d}"%x for x in EVENTS)+"""};
   for (size_t i=0;i<sizeof events/sizeof *events;++i){
      S_Wallet before=w;
      w=fn_apply_event(w,events[i][0],events[i][1]);
      fwrite(&before,sizeof(before),1,stdout);
      fwrite(&w,sizeof(w),1,stdout);
   }
   size_t cases[][2]={"""+",".join("{%d,%d}"%x for x in CASES)+"""};
   for (size_t i=0;i<sizeof cases/sizeof *cases;++i){
      for (size_t metric=0;metric<=25;++metric) word(fn_simulate(cases[i][0],cases[i][1],metric));
      word(fn_simulate(cases[i][0],cases[i][1],99));
   }
   return !!ferror(stdout);
}
"""

def answer(b):
    out=array("Q")
    for i in range(len(EVENTS)):
        out.extend(wallet(510,EVENTS[:i],b))
        out.extend(wallet(510,EVENTS[:i+1],b))
    for seed,n in CASES:
        r=seed
        ev=[]
        for _ in range(n):
            r=(r*48271+1)%2147483647
            ev.append((r%8,(r//8)%501))
        z=wallet(seed%1001,ev,b)
        avail=z[0]-z[18]
        allowance=max(0,z[7]-z[6])
        buy=0 if z[16] or z[17] else min(avail,allowance)
        out.extend(z[:18]+(avail,allowance,buy,z[2]-z[4],z[18],z[19],z[22],0,1))
    return out.tobytes()

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files=inputs()
    base=sigs(nova_source(files[0],"stock")[0])
    assert len(base)==24
    with TemporaryDirectory() as work:
        root=Path(work)
        def run(*cmd):
            res=sp.run(cmd,cwd=root,capture_output=True)
            assert not res.returncode and not res.stderr, (cmd,res.stderr[:256])
            return res.stdout
        (root/"caller.c").write_text(caller(base))
        run('gcc','-std=c11','-O1','-c','caller.c')
        for b,raw in sorted(files.items()):
            want=answer(b)
            for name in ARMS[2:]:
                code=nova_source(raw,name)[0]
                assert sigs(code)==base
                (root/"unit.c").write_text(code)
                for cc in ['gcc','clang']:
                    run(cc,'-std=c11','-O1','-DNOVA_CAP=16384','unit.c','caller.o','-o','check')
                    assert run('./check')==want, (b,name,cc)
            print("ok",b,len(want),flush=True)
