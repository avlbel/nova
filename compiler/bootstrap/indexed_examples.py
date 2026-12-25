"""Element reads, writes, nested indices and competing traps."""

from param_fields import PAIR

CELL = "struct Cell { value:i32 }\n"
SLOT = "struct Slot { dest:usize }\n"


def reads(n):
    return PAIR + "fn f(a:&Array<A>,b:&Array<B>,i:usize)->i32{\nvar t:i32=0\n" + (
        "if b[i].n{t=t+((a)[i]).n}\n" * n + "return t\n}")


def writes(n):
    return CELL + "fn f(a:&mut Array<Cell>,i:usize){\n" + (
        "a[i].value=a[i].value+1\n" * n + "}")


def nested(n):
    return CELL + SLOT + "fn f(a:&Array<Cell>,b:&Array<Slot>,i:usize)->i32{\nvar t:i32=0\n" + (
        "t=t+a[b[i].dest].value\n" * n + "return t\n}")


def indirect(n):
    return CELL + "fn f(a:&Array<Cell>,i:usize)->i32{\nvar t:i32=0\n" + (
        "if true{let p=a[i]\nt=t+p.value}\n" * n + "return t\n}")


def programs():
    yield "indexed", PAIR + """fn read(a:&Array<A>,b:&Array<B>,i:usize)->i32{
 if i<b.len && b[i].n{return ((a)[i]).n}
 return 0
}
fn main()->i32{
 var a=Array<A>()
 var b=Array<B>()
 b.push(B{n:false})
 if read(&a,&b,0)!=0{return 1}
 a.push(A{n:2})
 a.push(A{n:42})
 b.push(B{n:true})
 if read(&a,&b,1)==42 && read(&a,&b,2)==0{return 0}
 return 2
}""", None
    yield "mutate", CELL + """struct Cursor { pos:usize }
fn step(i:&mut Cursor)->usize{
 let old=i.pos
 i.pos=i.pos+1
 return old
}
fn write(a:&mut Array<Cell>,i:&mut Cursor){
 a[step(&mut i)].value=42
}
fn main()->i32{
 var a=Array<Cell>()
 a.push(Cell{value:1})
 var i=Cursor{pos:0}
 write(&mut a,&mut i)
 if a[0].value==42 && i.pos==1{return 0}
 return 1
}""", None
    yield "nestedIndex", nested(1) + """
fn main()->i32{
 var a=Array<Cell>()
 var b=Array<Slot>()
 a.push(Cell{value:1})
 a.push(Cell{value:42})
 b.push(Slot{dest:1})
 if f(&a,&b,0)==42{return 0}
 return 1
}""", None
    yield "emptyIndex", CELL + """fn read(a:&Array<Cell>)->i32{
 return a[0].value
}
fn main()->i32{
 let a=Array<Cell>()
 return read(&a)
}""", "index out of range"
    yield "innerIndex", CELL + SLOT + """fn read(a:&Array<Cell>,b:&Array<Slot>)->i32{
 return a[b[0].dest].value
}
fn main()->i32{
 let a=Array<Cell>()
 let b=Array<Slot>()
 return read(&a,&b)
}""", "index out of range"
    yield "rhs", CELL + """fn write(a:&mut Array<Cell>,d:i32){
 a[0].value=1/d
}
fn main()->i32{
 var a=Array<Cell>()
 write(&mut a,0)
 return 0
}""", "zero divisor"
