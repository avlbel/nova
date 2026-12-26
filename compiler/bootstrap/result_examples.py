"""Call-result uses with assignment, effects and a precise first trap."""

from result_fields import FACTORIES


def shapes(n):
    for head, body in (
        ("let p=make()", "t=t+p.n"),
        ("var p=make()", "p=make()\np.n=p.n+1\nt=t+p.n"),
        ("let p=echo(echo(make()))", "t=t+((p)).n"),
        ("let p:A=make()", "t=t+p.n"),
    ):
        yield FACTORIES + f"fn f()->i32{{\n{head}\nvar t:i32=0\n" + (
            body + "\n") * n + "return t\n}"


def programs():
    # Compare the field read on the local with a read through a reference.
    # This also exercises pointer checks in the instrumented C build.
    readers = FACTORIES + "fn value(a:&A)->i32{return a.n}\n"
    yield "resultCopy", readers + """fn main()->i32{
 var p=make()
 let q=echo(p)
 p=echo(A{n:1})
 p.n=p.n+1
 if p.n+q.n==42 && value(&q)==40{return 0}
 return 1
}""", None
    yield "resultEffects", FACTORIES + """fn take(a:&mut A)->A{
 let n=a.n
 a.n=n+1
 return A{n:n}
}
fn main()->i32{
 var counter=make()
 let p=echo(take(&mut counter))
 if p.n==40 && p.n+counter.n==81{return 0}
 return 1
}""", None
    yield "resultOwners", readers + """fn main()->i32{
 let make=flag()
 var p=make()
 if make.n{p.n=p.n+2}
 if p.n==42 && value(&p)==42{return 0}
 return 1
}""", None
    yield "resultFirst", FACTORIES + """fn read(a:&Array<A>,d:i32)->i32{
 let p=echo(a[0])
 return p.n/d
}
fn main()->i32{
 let a=Array<A>()
 return read(&a,0)
}""", "index out of range"
    yield "resultUnused", FACTORIES + """fn read(d:i32)->i32{
 let p=echo(A{n:2/d})
 return 1
}
fn main()->i32{return read(0)}""", "zero divisor"
    yield "resultWrite", FACTORIES + """fn read(d:i32)->i32{
 var p=make()
 p=echo(A{n:d})
 return 1/p.n
}
fn main()->i32{return read(0)}""", "zero divisor"
