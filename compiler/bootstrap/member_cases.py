"""Inputs isolating the point at which a direct field fact becomes usable."""

from snapshot_ref import example


def controls():
    return [
        example("if let x=a[h] && let y=b[q]{return ((x)).cost+y.cost}"),
        example("if let x=a[q]{return x.cost}"),
        example("let s=make(3)\nlet t=s\nif let x=s[h]{return x.cost}"),
        example("let x=h\nif let x=a[q]{return x.cost}"),
        example("ghost()\nif let x=a[h]{return x.cost}"),
    ]



def nested():
    return """struct Amount {
 value: i32
}
entity Order {
 key: usize
 cost: Amount
}
fn amount(a:&Store<Order>,h:Order?)->i32{
 if let x=a[h]{return (((x)).cost).value}
 return 0
}"""


def mixed(n):
    return example(
        "if let x=a[h] && let y=b[q]{\nvar t:i32=0\n"
        + "if y.cost{t=t+((x)).cost}\n" * n + "return t\n}"
    ).replace("entity Task {\n key: usize\n cost: i32", "entity Task {\n key: usize\n cost: bool")


def payload(n, *, access=True):
    fields = "".join(f" v{i}:i32\n" for i in range(n))
    if access:
        body = "if let x=a[h]{\nvar t:i32=0\n" + "".join(
            f"t=t+x.v{i}\n" for i in reversed(range(n))
        ) + "return t\n}"
    else:
        body = "if flag{return 0}"
    return example(body).replace(" cost: i32\n", fields, 1)


def programs():
    # The same field spelling has unrelated types in the two entities.
    yield "mixed", """entity Job {
 key: usize
 cost: i32
}
entity Task {
 key: usize
 cost: bool
}
fn main()->i32{
 var a=Store<Job>(2)
 var b=Store<Task>(2)
 let h=a.create(Job{key:0,cost:41})
 let q=b.create(Task{key:1,cost:true})
 if let x=a[h] && let y=b[q] && ((y)).cost {
    if !a.delete(h) || !b.delete(q){return 1}
    let fresh=a.create(Job{key:0,cost:7})
    if let z=a[fresh]{
        if x.cost==41 && z.cost==7 && y.cost{return 0}
    }
 }
 return 2
}""", None
    yield "nested", nested() + """
fn main()->i32{
 var s=Store<Order>(2)
 let h=s.create(Order{key:0,cost:Amount{value:27}})
 if amount(&s,h)!=27{return 1}
 if !s.delete(h){return 2}
 if amount(&s,h)!=0{return 3}
 return 0
}""", None
