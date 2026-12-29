"""Cross-check finite scalar updates, unsupported forms and order of two traps."""
from pathlib import Path
import tempfile,subprocess
from compiler01 import Compiler
from slot_update import SlotCompiler

program = """struct R { x:usize
y:usize }
fn field(a:R)->usize { return a.x }
fn replace(a:R,n:usize)->R {
    var b=a
    b.x=n
    return b
}
fn two(a:R,n:usize)->R {
    var b=a
    b.y=n
    return b
}
fn use(a:R,n:usize)->R {
    return two(replace(a,n),field(a))
}
fn inspect(a:R,n:usize)->R {
    var b=a
    b.x=n
    b.y=a.x
    return b
}
fn change(a:R,n:usize)->R {
    if n > 0 {
        var b=a
        b.x=n
    }
    return a
}
fn reference(a:&R)->usize {return a.x}
fn borrow(a:R)->R {
    return two(a,reference(&a))
}
fn fail(a:R,n:usize)->R {
    var b=a
    b.y=b.x-n
    return b
}
fn ordered(a:R,n:usize)->R {
    return two(fail(a,n),n/a.y)
}
"""
driver = """
int main(int argc, char **argv){
 S_R a={3,0};
 if (argc>1) { fn_ordered(a, argc==2 ? 4 : 0); return 99; }
 for (size_t i=0;i<1024;i++) {
   a.f_x=i;
   S_R z=fn_use(a,2*i);
   if (z.f_y!=i||z.f_x!=2*i) return 1;
   z=fn_change(a,i+1); if (z.f_x!=i) return 2;
   z=fn_inspect(a,i+1); if (z.f_x!=i+1||z.f_y!=i) return 3;
   z=fn_borrow(a); if (z.f_y!=i) return 4;
 }
 return 0;
}
"""
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as work:
        out=Path(work)/"test"
        for cc in ("gcc","clang"):
            controls=[]
            for C in (Compiler,SlotCompiler):
                c=C(program,opt_ranges=True)
                text=c.build(library=True)
                if C is SlotCompiler:
                    assert set(c.slots)=={"field","replace","two","use","fail","ordered"}, c.slots
                subprocess.run([cc,"-std=c11","-O3","-x","c","-","-o",out],input=(text+driver).encode(),check=True)
                responses=[]
                for i in range(3):
                    r=subprocess.run([out,*["x"]*i],capture_output=True)
                    assert (r.returncode==0)==(i==0)
                    responses.append((r.returncode,r.stdout,r.stderr))
                controls.append(responses)
            assert controls[0]==controls[1]
            print(cc,controls[0])
