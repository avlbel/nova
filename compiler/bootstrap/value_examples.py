"""Programs and repeated field uses on copies of by-value parameters."""

from value_fields import PAIR


def shapes(n):
    for head, body in (
        ("let p=a", "t=t+p.n"),
        ("var p=a", "p=other\np.n=p.n+1\nt=t+p.n"),
        ("let p=((a))", "t=t+((p)).n"),
        ("let p:A=a", "t=t+p.n"),
    ):
        yield PAIR + f"fn f(a:A,other:A)->i32{{\n{head}\nvar t:i32=0\n" + (
            body + "\n") * n + "return t\n}"


def programs():
    readers = PAIR + "fn get(a:&A)->i32{return a.n}\n"
    yield "valueCopy", readers + """fn read(a:A)->i32{
 var x=a
 let y=a
 x.n=2
 if x.n+y.n==42 && get(&y)==40 && a.n==40{return 0}
 return 1
}
fn main()->i32{return read(A{n:40})}""", None
    yield "valueOwners", readers + """fn read(a:A,b:B,other:A)->i32{
 let x=b
 var y=a
 if x.n{y=other}
 if y.n==42 && get(&y)==42{return 0}
 return 1
}
fn main()->i32{return read(A{n:1},B{n:true},A{n:42})}""", None
    yield "valueEffects", readers + """fn inc(a:&mut A){
 a.n=a.n+1
}
fn read(a:A)->i32{
 var x=a
 inc(&mut x)
 if x.n==42 && get(&a)==41{return 0}
 return 1
}
fn main()->i32{return read(A{n:41})}""", None
    yield "valueFirst", PAIR + """fn read(a:A,x:&Array<A>)->i32{
 let y=a
 return x[0].n/y.n
}
fn main()->i32{
 let x=Array<A>()
 return read(A{n:0},&x)
}""", "index out of range"
    yield "valueDivisor", PAIR + """fn read(a:A,other:A)->i32{
 var p=a
 p=other
 return 1/p.n
}
fn main()->i32{return read(A{n:1},A{n:0})}""", "zero divisor"
    yield "valueUnused", PAIR + """fn read(a:A)->i32{
 let p=a
 return 1
}
fn start(d:i32)->i32{return read(A{n:2/d})}
fn main()->i32{return start(0)}""", "zero divisor"
