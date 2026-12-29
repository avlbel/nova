"""Reconstruct the archived decisions that changed, by original source and token edit."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from array_replay import ACCEPT, LIMITED
import verify


def audit(file):
    rows={}
    accepted=set()
    summaries={}
    for line in file.read_text().splitlines():
        if line.startswith("summary "):
            _,group,count,old,new,changes,unique,a,b=line.split()
            assert a!=b or changes=="0"
            summaries[int(group)]=tuple(map(int,(count,old,new,changes,unique)))
            continue
        _,group,index,h,py,old,new=line.split()
        assert _=="delta" and json.loads(old)["reason"]=="body"
        key=int(group),int(index)
        assert key not in rows
        why=json.loads(new)["reason"] if new!="ok" else "ok"
        if why=="ok":
            assert py=="ok"
            accepted.add(h)
        rows[key]=(h,py.split("@")[0],why)
    assert set(summaries)==set(range(6))
    assert tuple(map(sum,zip(*(r[:4] for r in summaries.values()))))==(200575,5649,5829,489)
    assert len(rows)==489 and len({h for h,_,_ in rows.values()})==184 and len(accepted)==48
    counts=Counter()
    for g,(_,old,new,changed,_) in summaries.items():
        subset=[r for (group,_),r in rows.items() if group==g]
        assert len(subset)==changed and sum(why=="ok" for _,_,why in subset)==new-old

    def inspect(name,group,index,data,token):
        row=rows.pop((group,index),None)
        if not row:
            return
        h,py,reason=row
        assert h==sha256(data).hexdigest()
        assert name in ACCEPT|{LIMITED}
        if reason=="ok":
            assert name in ACCEPT
        if reason=="unknown_variable":
            assert token in (b"let",b".") and py=="E_TYPE"
        counts[name,reason]+=1

    # Source files precede generated cases in group 0. Groups 1..5 replace one token.
    index=0
    for j,(name,src) in enumerate(verify.corpus()):
        raw=src.encode()
        inspect(name,0,j,raw,b"")
        for start,end,*rest in verify.oracle(src):
            if start==end:
                continue
            for group,repl in enumerate((b"",b'"',b"?",b"\n",b"="),1):
                if (group,index) in rows:
                    inspect(name,group,index,raw[:start]+repl+raw[end:],raw[start:end])
            index+=1
    assert index==33884 and not rows
    for (name,reason),n in sorted(counts.items()):
        print(name,reason,n)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    audit(Path(__file__).with_name("array-change")/"archive.txt")
