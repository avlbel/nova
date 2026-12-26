"""Literals, local copies and first failures with real field uses."""

from record_fields import PAIR


def shapes(n):
    for head, body in (
        ("let p=A{n:2}", "t=t+p.n"),
        ("var p=A{n:2}", "p.n=p.n+1\nt=t+p.n"),
        ("let x=a[0]\nvar p=x", "t=t+p.n"),
        ("let p:A=A{n:2}", "t=t+p.n"),
    ):
        yield PAIR + f"fn f(a:&Array<A>)->i32{{\n{head}\nvar t:i32=0\n" + (
            body + "\n") * n + "return t\n}"


def programs():
    readers = PAIR + "fn read(a:&A)->i32{return a.n}\n"
    yield "recordLiteral", readers + """fn main()->i32{
 var a=A{n:41}
 let b=B{n:true}
 if b.n{a.n=a.n+1}
 if a.n==42 && read(&a)==42{return 0}
 return 1
}""", None
    yield "recordCopy", readers + """fn main()->i32{
 var a=Array<A>()
 a.push(A{n:40})
 let x=a[0]
 var y=x
 y.n=2
 a[0].n=7
 if x.n+y.n==42 && read(&y)==2 && a[0].n==7{return 0}
 return 1
}""", None
    yield "recordEffect", readers + """fn inc(a:&mut A)->i32{
 a.n=a.n+1
 return a.n
}
fn main()->i32{
 var x=A{n:41}
 let p=A{n:inc(&mut x)}
 if p.n==42 && x.n==42{return 0}
 return 1
}""", None
    yield "recordIndex", PAIR + """fn read(d:i32)->i32{
 var a=Array<A>()
 let x=a[0]
 var y=x
 return y.n/d
}
fn main()->i32{return read(0)}""", "index out of range"
    yield "recordTrap", PAIR + """fn read(d:i32)->i32{
 let x=A{n:1/d}
 return 0
}
fn main()->i32{return read(0)}""", "zero divisor"
    yield "recordDivisor", PAIR + """fn read(d:i32)->i32{
 var x=A{n:1}
 x=A{n:d}
 return 1/x.n
}
fn main()->i32{return read(0)}""", "zero divisor"
