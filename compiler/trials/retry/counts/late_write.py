"""Partial proof when a later iteration observes a non-zero previous write."""
import signal
import subprocess
import tempfile
from pathlib import Path
from counter_example import SRC, read, t
from count_trial import old

source=SRC.replace('    if u == 1', '''    if u == 2 { p.m = p.m + 1 }
    if u == 1''').replace('    return p\n}\n\nfn walk','''    p.n = u
    p.m = u
    return p
}

fn walk''')
driver="""
#include <stdio.h>
int main(int argc, char **argv){
  size_t data[]={SIZE_MAX, argc==1?1:(argc==2?2:0)};
  Array_0_usize src={.len=argc==4?1:2,.data=data};
  S_T s=fn_walk(&src);
  printf("%zu %zu %zu\\n",s.f_n,s.f_m,s.f_r);
}
"""
if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    assert read(source,0)==read(source,1)==dict(r=1)
    c=t.passing.Compiler(source,opt_ranges=True)
    lib=c.build(library=True)
    outputs=[lib]
    for lvl in (0,1):
        outputs += [t.passing.choose(c,lib,'walk',levels=lvl)[0], t.choose(c,lib,'walk',levels=lvl)[0]]
    with tempfile.TemporaryDirectory() as work:
        wd=Path(work)
        expected=None
        for txt in outputs:
            for cc,san in (("gcc",False),("clang",False),("gcc",True),("clang",True)):
                (wd/"unit.c").write_text(txt+driver)
                subprocess.run([cc,"-std=c11",*old.flags(cc,san),*(["-no-pie"] if san else []),"-DNOVA_CAP=32","unit.c","-o","check"],cwd=wd,check=True)
                actual=[]
                for extra in range(4):
                    p=subprocess.run(["./check"]+["a"]*extra,cwd=wd,capture_output=True,
                                     env=old.CHECK_ENV,timeout=10)
                    if extra<3:
                        assert (p.returncode,p.stdout)==(-signal.SIGABRT,b'')
                        pos = ("13:11","20:23","22:11")[extra]
                        assert p.stderr==f"{pos}: Nova trap: overflow\n".encode()
                    else:
                        assert (p.returncode,p.stdout,p.stderr)==(0,b'18446744073709551615 18446744073709551615 1\n',b'')
                    actual.append((p.returncode,p.stdout,p.stderr))
                if expected is None:
                    expected=actual
                    assert len(set(expected))==4
                    print(expected)
                assert actual==expected
    print(len(outputs)*4*len(expected), "runs")
