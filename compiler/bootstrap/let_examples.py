"""Observe copies after writes, index effects, and the first failing operation."""

from indexed_examples import CELL, SLOT
from param_fields import PAIR


def repeated(n):
    return CELL + "fn f(a:&Array<Cell>,i:usize)->i32{\nlet p=a[i]\nvar t:i32=0\n" + (
        "t=t+p.value\n" * n + "return t\n}")


def changes(n):
    return CELL + "fn f(a:&mut Array<Cell>,i:usize)->i32{\nvar t:i32=0\n" + (
        "if true{let p=a[i]\na[i].value=2\nt=t+p.value}\n" * n + "return t\n}")


def nested(n):
    return CELL + SLOT + "fn f(a:&Array<Cell>,b:&Array<Slot>,i:usize)->i32{\nvar t:i32=0\n" + (
        "if true{let p=a[b[i].dest]\nt=t+p.value}\n" * n + "return t\n}")


def annotated(n):
    return CELL + "fn f(a:&Array<Cell>,i:usize)->i32{\nlet p:Cell=a[i]\nvar t:i32=0\n" + (
        "t=t+p.value\n" * n + "return t\n}")


def programs():
    yield "oldValue", CELL + """fn read(a:&mut Array<Cell>,i:usize)->i32{
 let p=a[i]
 a[i].value=2
 let q=a[i]
 a[i].value=3
 return p.value+q.value
}
fn main()->i32{
 var a=Array<Cell>()
 a.push(Cell{value:40})
 let sum=read(&mut a,0)
 if sum==42 && a[0].value==3{return 0}
 return 1
}""", None
    yield "once", CELL + """struct Cursor { pos:usize }
fn step(c:&mut Cursor)->usize{
 let old=c.pos
 c.pos=c.pos+1
 return old
}
fn read(a:&Array<Cell>,c:&mut Cursor)->i32{
 let p=a[step(&mut c)]
 return p.value+p.value
}
fn main()->i32{
 var a=Array<Cell>()
 a.push(Cell{value:21})
 var c=Cursor{pos:0}
 let sum=read(&a,&mut c)
 if c.pos==1 && sum==42{return 0}
 return 1
}""", None
    yield "twoOwners", PAIR + """fn read(a:&Array<A>,b:&Array<B>)->i32{
 let x=a[0]
 let y=b[0]
 if y.n{return x.n}
 return 1
}
fn main()->i32{
 var a=Array<A>()
 var b=Array<B>()
 a.push(A{n:0})
 b.push(B{n:true})
 return read(&a,&b)
}""", None
    yield "emptyCopy", CELL + """fn read(a:&Array<Cell>,d:i32)->i32{
 let p=a[0]
 return p.value/d
}
fn main()->i32{
 let a=Array<Cell>()
 return read(&a,0)
}""", "index out of range"
    yield "unusedCopy", CELL + """fn read(a:&Array<Cell>)->i32{
 let p=a[0]
 return 0
}
fn main()->i32{
 let a=Array<Cell>()
 return read(&a)
}""", "index out of range"
    yield "oldDivisor", CELL + """fn read(a:&mut Array<Cell>)->i32{
 let p=a[0]
 a[0].value=1
 return 42/p.value
}
fn main()->i32{
 var a=Array<Cell>()
 a.push(Cell{value:0})
 return read(&mut a)
}""", "zero divisor"
