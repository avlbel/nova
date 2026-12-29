"""Resist changes to spelling and catch a positional or binding shortcut."""
from itertools import product

FUNC = "fn choose(a:&mut Array<usize>,v:usize)->usize{return v}\n"
HEAD = "fn test(root:&mut Array<usize>, r:&mut Array<usize>){\n"
LEFT = "root[choose(&mut root,0)]"
RIGHT = "choose(&mut r,r.len)"


def controls():
    for aliases,read,prefix,newlines in product(
        (("root","r","choose"),("q","queue","f"),("items","items_more","next_step")),
        ("r.len","((r)).len","(r)[0]","r[1]","r[18446744073709551615]"),
        ("","// Первая строка с ёжиком\n"), ("\n","\r\n")):
        dest,src,fn=aliases
        lhs=f"{dest}[{fn}(&mut {dest},0)]"
        rhs=f"{fn}(&mut ({src}),{read.replace('r',src)})"
        head=HEAD.replace("root:",dest+":").replace(", r:",", "+src+":")
        raw=prefix+FUNC.replace("choose",fn)+head+"\t"+lhs+"="+rhs+"\n}\n"
        yield "rename",lhs+"="+rhs,raw.replace("\n",newlines).encode(),True

    def example(name,rhs,functions=FUNC,head=HEAD,before="",after="",lhs=LEFT,change=False):
        raw=functions+head+before+lhs+"="+rhs+"\n}\n"+after
        return "guard",name,raw.encode(),change

    for idx in ("false","true","2147483648+0","18446744073709551616","1"*101,
                "absent","bad()","-1","r.len","root.len","choose(&mut r,0)"):
        yield example(idx,f"choose(&mut r,r[{idx}])")
    for value in ("r.remove(0)", "missing()", "r.len+absent", "r.len+0", "root.len",
                  "r[0]+1", "r[false]+1", "choose(&mut r,0)"):
        yield example(value, f"choose(&mut r,{value})")
    yield example("missing",RIGHT.replace("choose","missing"))
    yield example("mismatch",RIGHT.replace("r.len","root[0]"))
    yield example("later link",RIGHT,after="fn a()->usize{return b()}\nfn b()->usize{return 0}")
    yield example("prior error",RIGHT,before="let a=false+1\n")
    yield example("bad syntax",RIGHT,before="let =true\n")
    yield example("short circuit", "false && ("+RIGHT+"==0)")
    yield example("field",RIGHT,lhs=LEFT+".missing")
    yield example("unknown",RIGHT,lhs=LEFT.replace("root[","missing["))
    yield example("shared",RIGHT,head=HEAD.replace("r:&mut","r:&"))
    yield example("readonly",RIGHT,head=HEAD.replace("root:&mut","root:&"))
    yield example("wrong return","other(&mut r,r.len)",FUNC+"fn other(a:&mut Array<usize>,v:usize)->bool{return false}\n")
    yield example("wrong type","other(&mut r,r.len)",FUNC+"fn other(a:&mut Array<usize>,v:i32)->usize{return 0}\n")
    yield example("arity","other(&mut r,r.len)",FUNC+"fn other(a:&mut Array<usize>)->usize{return 0}\n")
    yield example("preceding valid",RIGHT,before="root[0]=r.len\n",change=True)
    yield example("block",RIGHT,before="if true {\n",after="}\n",change=True)
