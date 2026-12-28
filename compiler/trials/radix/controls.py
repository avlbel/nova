"""Preregistered restrictions and small form and diagnostic controls."""
from cases import TASKS, assignments, canonical, draft, template, stamp
from terminal import DENIED, allowed, compact, inspect, patch, response, view
from contract import DONE, EXAMPLES, EXPECTED
from judge import expected, generate
import argparse
import json


def key(task,pair):
    _,slots = template(task,pair)
    return "|".join(f"{s.line}:{s.atom}:{s.wanted}" for s in slots if s.atom!=s.wanted)


def distinguish():
    """Short probes alone separate the numerical edits, including swapped lows."""
    from itertools import pairwise, product
    from operator import eq, gt, lt, ne
    from cases import NUMBERS
    from judge import samples, split, BASES

    def high(xs,a,b,c,d):
        h = low = 0
        for x in xs:
            h += split(x,a)[0]
            low += split(x,b)[1]
            h += split(low,c)[0]
            low = split(low,d)[1]
        return h

    for t in TASKS:
        rows = [tuple(x) for x in samples(t) if len(x)<8]
        want = [expected(t,x) for x in rows]
        use = ne if t=="S" else lt
        i = int(t=="T")
        assert [f for f in (eq,gt,lt,ne) if all(
            sum(f(a[i],b[0]) for a,b in pairwise(x))==w[0]
            for x,w in zip(rows,want))] == [use]
        if t=="T":
            assert any(w[2]!=w[4] for w in want)
        for j,r in enumerate(BASES[t]):
            values = [[a[j-len(BASES[t])] for a,b in pairwise(x) if use(a[i],b[0])] for x in rows]
            assert [v for v in product(map(int,NUMBERS),repeat=4) if all(
                high(xs,*v)==w[1+2*j] for xs,w in zip(values,want))] == [(r,)*4]


def check(run_cli):
    distinguish()
    for task in TASKS:
        size = 3 if task=="S" else 5
        answers = [" ".join(map(str,expected(task,rows)[:size])) for rows in EXAMPLES[task]]
        assert answers==EXPECTED[task].split("|")[1:]
    replies = {}
    for pair in range(6):
        group = [s for s in assignments().values() if s["pair"]==pair]
        assert len(group)==2 and group[0]["order"]==group[1]["order"]
        assert {s["positions"] for s in group}=={True, False}
        for task in TASKS:
            code = key(task,pair)
            assert patch(task,pair,code) == canonical(task,pair)
            assert patch(task,pair,code.replace(" ","")) == canonical(task,pair)
            if task=="T":
                _,slots = template(task,pair)
                good = next(s for s in slots if s.atom=="(131072 + 131072)")
                unique = code.replace(str(good.line)+":(","*:(")
                assert unique!=code and patch(task,pair,unique)==canonical(task,pair)
            part = code.split("|")[0]
            for bad in ("", "0:1:2", "*:524288:262144" if task=="T" else "*:1048576:524288",
                        part+"|"+part,part+";",part+"\n",code+"|"+code+"|"+code,
                        part.rsplit(":",1)[0]+":return 1", part.rsplit(":",1)[0]+":0",
                        part.rsplit(":",1)[0]+":"+part.split(":")[1]):
                try:
                    patch(task,pair,bad)
                except ValueError:
                    continue
                raise AssertionError(bad)
            for original,text in enumerate((canonical(task,pair),draft(task,pair))):
                _,decision,_ = generate(task,text)
                if run_cli:
                    assert inspect(text)==decision
                replies[text] = decision
                full, brief = (json.loads(view(decision,f)) for f in (True,False))
                if original:
                    assert full["reason"]=="same radix"
                    values = full.pop("operands")
                    assert len(values)==4 and brief.pop("operands")==[v for _,v in values]
                    for pos,num in values:
                        line,col = map(int,pos.split(":"))
                        if num is not None:
                            assert text.splitlines()[line-1][col-1:].strip().lstrip("0")==str(num)
                assert full==brief
            for setup in group:
                log = []
                def send(*args):
                    reply = response(task,setup,log,list(args),replies.__getitem__)
                    log.append(dict(args=list(args), text=reply))
                    return reply
                assert send("card") and send("final","same")==DENIED
                assert send("read","1","2").startswith("1 //")
                assert send("read","0","2")==DENIED and send("read","1")==DENIED
                assert send("find","while")!="нет строк"
                assert json.loads(send("first",code))["applied"]
                assert send("first",code)==DENIED
                assert send("read")=="\n".join(f"{n} {s}" for n,s in enumerate(
                    canonical(task,pair).splitlines(),1))
                for _ in range(7):
                    assert send("find","count")!=DENIED
                assert send("read")==DENIED
                assert send("final","same")==DONE
    print("verified conditions, 12 drafts, 12 correct, CLI", run_cli)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cli",action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    check(args.cli)
