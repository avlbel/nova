"""Programs and repeated field shapes for parameter targets."""

from param_fields import PAIR


def repeated(n):
    return PAIR + "fn f(a:&A,b:B)->i32{\nvar t:i32=0\n" + (
        "if b.n{t=t+((a)).n}\n" * n + "return t\n}")


def writes(n):
    return PAIR + "fn f(a:&mut A)->i32{\n" + "a.n=a.n+1\n" * n + "return a.n\n}"


def programs():
    yield "update", PAIR + """fn update(a:&mut A,b:B){
 if b.n{a.n=((a)).n+2}
}
fn main()->i32{
 var a=A{n:40}
 update(&mut a,B{n:true})
 update(&mut a,B{n:false})
 if a.n==42{return 0}
 return 1
}""", None
    yield "copies", """struct Cell { n:i32 }
struct Box { inside:Cell }
fn read(b:Box)->i32{return b.inside.n}
fn bump(b:&mut Box){
 b.inside.n=b.inside.n+1
}
fn main()->i32{
 var b=Box{inside:Cell{n:10}}
 let saved=read(b)
 bump(&mut b)
 if saved==10 && read(b)==11{return 0}
 return 1
}""", None
    yield "sameName", """struct Price { cost:i32 }
entity Task {
 key:usize
 cost:i32
}
fn add(a:&Price,s:&mut Store<Task>,h:Task?)->i32{
 if let x=s[h] && a.cost>0{
    if !s.delete(h){return 1}
    return a.cost+x.cost
 }
 return 2
}
fn main()->i32{
 let p=Price{cost:11}
 var s=Store<Task>(2)
 let h=s.create(Task{key:1,cost:31})
 if add(&p,&mut s,h)==42 && add(&p,&mut s,h)==2{return 0}
 return 1
}""", None
    yield "divisor", """struct Item { divisor:i32 }
fn read(p:&Item)->i32{
return 20/p.divisor
}
fn main()->i32{
 let x=Item{divisor:0}
 return read(&x)
}""", "zero divisor"
