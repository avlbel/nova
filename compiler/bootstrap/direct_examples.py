"""Direct value copies, independent state, side effects and first failures."""

from direct_fields import HEAD


def shapes(n):
    for head, body in (
        ("let x=make()\nlet y=x", "t=t+y.n"),
        ("let x=A{n:1}\nvar y=x", "y.n=y.n+1\nt=t+y.n"),
        ("let x=make()\nvar y=x", "y=A{n:3}\nt=t+y.n"),
        ("let x=A{n:1}\nlet y=x\nlet z=y", "t=t+z.n"),
    ):
        yield HEAD + "fn f()->i32{\n" + head + "\nvar t:i32=0\n" + (body + "\n") * n + "return t\n}"


def programs():
    reader = HEAD + "fn read(a:&A)->i32{return a.n}\n"
    yield "directCopy", reader + """fn main()->i32{
 let x=make()
 var y=x
 y.n=41
 if x.n+y.n==42 && read(&y)==41{return 0}
 return 1
}""", None
    yield "directOwners", reader + """fn main()->i32{
 let x=make()
 var y=x
 if x.n==1{
  let flag=B{n:true}
  let selected=flag
  if !selected.n{return 1}
 }
 y=A{n:2}
 if y.n==2 && read(&y)==2 && x.n==1{return 0}
 return 1
}""", None
    yield "directOnce", HEAD + """fn bump(p:&mut A)->A{
 p.n=p.n+1
 return A{n:p.n}
}
fn main()->i32{
 var p=A{n:0}
 let x=bump(&mut p)
 var y=x
 y.n=40
 if p.n+x.n+y.n==42{return 0}
 return 1
}""", None
    yield "directTrap", HEAD + """fn broken(d:i32)->A{
 return A{n:1/d}
}
fn main()->i32{
 let x=broken(0)
 let y=x
 return 0
}""", "zero divisor"
    yield "directFirst", HEAD + """fn bad(d:i32)->i32{
 var a=Array<A>()
 let x=A{n:a[0].n}
 let y=x
 return y.n/d
}
fn main()->i32{return bad(0)}""", "index out of range"
    yield "directWrite", HEAD + """fn bad(d:i32)->i32{
 let x=make()
 var y=x
 y.n=3/d
 return x.n
}
fn main()->i32{return bad(0)}""", "zero divisor"
