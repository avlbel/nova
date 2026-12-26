"""Success and first-trap checks for local arrays and element copies."""

from array_fields import PAIR


def shapes(n):
    for head, body in (
        ("var a=Array<A>()", "t=t+a[0].n"),
        ("var a=Array<A>()\nlet p=a[0]", "t=t+p.n"),
        ("var a=Array<A>()\nvar p=a[0]", "p.n=p.n+1\nt=t+p.n"),
        ("var a:Array<A> = Array<A>()", "t=t+a[0].n"),
    ):
        yield PAIR + f"fn f()->i32{{\n{head}\nvar t:i32=0\n" + (
            body + "\n") * n + "return t\n}"


def programs():
    yield "localArrayCopy", PAIR + """fn main()->i32{
 var a=Array<A>()
 a.push(A{n:40})
 let x=a[0]
 var y=a[0]
 y.n=2
 a[0].n=3
 if x.n+y.n==42 && a[0].n==3{return 0}
 return 1
}""", None
    yield "localArrayOwners", PAIR + """fn main()->i32{
 var a=Array<A>()
 var b=Array<B>()
 a.push(A{n:42})
 b.push(B{n:true})
 if b[0].n && a[0].n==42{return 0}
 return 1
}""", None
    yield "localArrayWrite", PAIR + """fn bump(a:&mut Array<A>){
 var copy=a[0]
 copy.n=copy.n+1
 a[0]=copy
}
fn main()->i32{
 var a=Array<A>()
 a.push(A{n:41})
 bump(&mut a)
 if a[0].n==42{return 0}
 return 1
}""", None
    yield "localArrayFirst", PAIR + """fn read(d:i32)->i32{
 var a=Array<A>()
 return a[0].n/d
}
fn main()->i32{return read(0)}""", "index out of range"
    yield "localArrayUnused", PAIR + """fn main()->i32{
 var a=Array<A>()
 var x=a[0]
 x.n=1
 return 0
}""", "index out of range"
    yield "localArrayDivisor", PAIR + """fn main()->i32{
 var a=Array<A>()
 a.push(A{n:2})
 var x=a[0]
 x.n=0
 return 1/x.n
}""", "zero divisor"
