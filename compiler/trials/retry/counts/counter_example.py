"""Small closed programs for the arithmetic guard study. Run from counts/."""
import transition as t

SRC="""struct T {
    n: usize
    m: usize
    r: usize
}

fn start() -> T {
    return T { n: 0, m: 0, r: 0 }
}

fn leaf(x: T) -> T {
    var p = x
    p.n = p.n + 1
    return p
}

fn stage(x: T, u: usize) -> T {
    var p = x
    p.r = p.r + 1
    if u == 1 { return leaf(p) }
    p.n = p.n + 1
    return p
}

fn walk(data: &Array<usize>) -> T {
    var s = start()
    var i: usize = 0
    while i < data.len {
        let u = data[i]
        s = stage(s,u)
        i = i + 1
    }
    return s
}
"""

def read(src,level):
    c=t.passing.Compiler(src,opt_ranges=True)
    lib=c.build(library=True)
    old,plan=t.passing.choose(c,lib,"walk",levels=level)
    out,report=t.choose(c,lib,"walk",levels=level)
    assert c.done["stage"] in out and c.done["leaf"] in out and c.done["start"] in out
    if not report:
        assert old==out
        return {}
    proof=report["walk"]["stage"]["sites"]
    assert out!=old and out.count('"overflow"')+sum(map(len,proof.values()))==old.count('"overflow"')
    return {f:len(hits) for f,hits in proof.items()}

def check():
    both=dict(n=2,r=1)
    r=dict(r=1)
    n=dict(n=2)
    edits=[
        ("p.n = p.n + 1","p.n = p.n + 1",both),
        ("return leaf(p)","return leaf(leaf(p))",r),
        ("p.r = p.r + 1","p.r = p.r + 1\n    p = leaf(p)",r),
        ("p.n = p.n + 1","p.n = p.n + 1\n    p.r = p.r + 1",n),
        ("p.n = p.n + 1","p.n = 0\n    p.n = p.n + 1",both),
        ("p.n = p.n + 1","p.n = p.n + 1\n    p.n = 0\n    p.n = p.n + 1",r),
        ("p.n = p.n + 1","p.n = p.n + 1\n    p.n = p.r",r),
        ("p.n = p.n + 1","p.n = p.n + 1\n    p.n = 18446744073709551615",r),
        ("p.r = p.r + 1","p.r = p.r + 2",n),
        ("n: 0","n: 18446744073709551615",r),
        ("r: 0","r: 18446744073709551615",n),
        ("return T {","let y: usize = 0\n    return T {",{}),
        ("s = stage(s,u)","s = stage(s,u)\n        s.n = u",{}),
        ("s = stage(s,u)","s = stage(s,u)\n        s = start()",{}),
        ("s = stage(s,u)","s = stage(s,u)\n        s = stage(s,u)",{}),
        ("s = stage(s,u)","s = stage(s,u)\n        i = u",{}),
        ("i + 1","i + 2",{}),
        ("i < data.len","i <= data.len",{}),
        ("i < data.len","i < data.len + 1",{}),
        ("s = start()","s = T { n: 0, r: 0, m: 1 }",both),
        ("s = start()","s = T { n: 1, r: 0, m: 1 }",r),
    ]
    for before,after,expected in edits:
        assert before in SRC
        for level in (0,1):
            actual=read(SRC.replace(before,after,1),level)
            assert actual==expected,(before,after,actual,expected)
    print("ok",2*len(edits))
if __name__=="__main__":
    if not __debug__: raise SystemExit("keep assertions")
    check()
