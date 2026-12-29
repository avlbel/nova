"""Private controls on caller context, two possible first errors, no callbacks."""
from pathlib import Path
import tempfile
import subprocess as sp
from carry_calls import emit

PROGRAM="""struct Batch {
    a: usize
    b: usize
    c: usize
}
fn tick(x: Batch, div: usize, delta: usize) -> Batch {
    var y = x
    y.a = y.a / div
    y.b = y.b - delta
    return y
}
fn move(state: Batch, div: usize, delta: usize) -> Batch {
    return tick(state, div, delta)
}
fn run(count: usize, div: usize, delta: usize) -> usize {
    var row = Batch { a: 10, b: 5, c: 1 }
    var i: usize = 0
    while i < count {
        row = move(row, div, delta)
        i = i + 1
    }
    return row.a + row.b + row.c
}
"""
MAIN = """
int main(int argc, char **argv){
    printf("%zu\\n", fn_run(strtoul(argv[1],0,10),strtoul(argv[2],0,10),strtoul(argv[3],0,10)));
    return 0;
}
"""
base, _=emit(PROGRAM,mode="base")
opt, audit=emit(PROGRAM)
assert "run" in audit and "move" in audit["run"]
assert "nv_transfer_tick(" in opt and "nv_transfer_move(" in opt
for kwargs in [dict(limit=1),dict(depth=1),dict(budget=1)]:
    assert emit(PROGRAM, **kwargs)==(base,{})
for changed in [
    PROGRAM.replace("    return tick(state, div, delta)", "    while false { return state }\n    return tick(state, div, delta)"),
    PROGRAM.replace("    c: usize\n","").replace(", c: 1","").replace(" + row.c",""),
    PROGRAM.replace("    var i: usize = 0", "    var i: usize = 0\n    let other = row").replace("move(row,", "move(other,")
]:
    assert emit(changed)==emit(changed,mode="base")
samples=[("0","0","6"),("1","2","5"),("1","0","6"),("1","1","6"),("2","2","5")]
with tempfile.TemporaryDirectory() as work:
    wd=Path(work)
    for cc in ("gcc","clang"):
        all_res=[]
        for code in (base,opt):
            (wd/"code.c").write_text(code+MAIN)
            sp.run([cc,"-std=c11","-O3","-march=native","code.c","-o","out"],cwd=wd,check=True)
            data=[]
            for sample in samples:
                result=sp.run(["./out",*sample],cwd=wd,capture_output=True)
                data.append((result.returncode,result.stdout,result.stderr))
            all_res.append(data)
        assert all_res[0]==all_res[1]
        assert [x[1] for x in data[:2]]==[b"16\n",b"6\n"]
        assert all(x[0]<0 and b"Nova trap" in x[2] for x in data[2:])
        print(cc,audit,data)
