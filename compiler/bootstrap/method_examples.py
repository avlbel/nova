"""Cross-check snapshot, borrow, stale and foreign links in real programs."""

from method_fields import PAIR, ARGS


def shapes(n):
    for head, body in (
        ("let p=a.get(k)", "t=t+p.n"),
        ("let p=a.get_mut(k)", "p.n=p.n+1\nt=t+p.n"),
        ("let p=b.read(h)", "if p.n{t=t+1}"),
        ("let p:&A=a.get(k)", "t=t+p.n"),
    ):
        yield PAIR + f"fn f({ARGS})->i32{{\n{head}\nvar t:i32=0\n" + (
            body + "\n") * n + "return t\n}"


def programs():
    pool = PAIR + """fn main()->i32{
 var a=Pool<A>()
 let k=a.insert(A{n:41})
"""
    store = PAIR + """fn main()->i32{
 var b=Store<B>(1)
 let h=b.create(B{key:0,n:true})
"""
    yield "methodWrite", pool + """ let p=a.get_mut(k)
 p.n=p.n+1
 let q=a.get(k)
 if q.n==42{return 0}
 return 1
}""", None
    yield "methodSnapshot", store + """ let old=b.read(h)
 if !b.delete(h){return 1}
 let fresh=b.create(B{key:0,n:false})
 let now=b.read(fresh)
 if old.n && !now.n && !b.has(h){return 0}
 return 2
}""", None
    yield "methodBoth", pool + """ var b=Store<B>(1)
 let h=b.create(B{key:0,n:true})
 let p=a.get(k)
 let q=b.read(h)
 if q.n && p.n==41{return 0}
 return 1
}""", None
    yield "methodStale", pool + """ if !a.remove(k){return 1}
 let fresh=a.insert(A{n:0})
 let p=a.get(k)
 return 1/p.n
}""", "invalid link"
    yield "methodForeign", pool + """ var other=Pool<A>()
 let valid=other.insert(A{n:2})
 let x=other.get_mut(k)
 x.n=0
 return x.n
}""", "invalid link"
    yield "methodDeleted", store + """ if !b.delete(h){return 1}
 let fresh=b.create(B{key:0,n:true})
 let x=b.read(h)
 if x.n{return 0}
 return 2
}""", "invalid entity handle"
    yield "methodArgument", pool + """ var keys=Array<Link<A>>()
 let p=a.get(keys[0])
 return p.n
}""", "index out of range"
