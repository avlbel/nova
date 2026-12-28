"""Exercise the lossless projection and measure old requests before new participants."""
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import subprocess as sp

from present import SEED, edit, drafts, response, read_log, pack
from common import ROOT as PRIOR, TASKS
import charge

CORPUS="8752691b77b8a9f67bdbc8e2722d79eff0bf0f57"


def audit():
    rejected = [("a","@*\nX\n"), ("aa","@*\nX\n"), ("ab","@*\nX"), ("ab","X\n"),
                ("abc","@z\nX\n"), ("ba","@ab\nX\n"), ("ab","@a\nX\n"),
                ("abc","@*\n@ab\nX\n"), ("abc","@*\nX\n@a\n"), ("abc","@*\nX\n@ba\nT\n")]
    for names,wire in rejected:
        try:
            pack.decode(names,wire)
        except ValueError:
            continue
        raise AssertionError((names,wire))
    for src in ("","x","@x\ny\n","x\n@*\ny\n"):
        assert not pack.encode({"a":src,"b":src})
    rng = Random(SEED)
    words = ("", "\t ", "  ", "файл", "🟢", "\r", "x\r", "N"+"x"*40)
    runs = Counter()
    for _ in range(1500):
        names = rng.sample("abcdefgh",rng.randrange(2,9))
        base = [rng.choice(words) for _ in range(rng.randrange(1,40))]
        files={}
        for name in names:
            text=list(base)
            if rng.getrandbits(1):
                text.insert(rng.randrange(len(text)+1),rng.choice(words))
            if rng.getrandbits(1):
                text[rng.randrange(len(text))]=rng.choice(words)
            files[name]="\n".join(text)+"\n"
        raw=pack.encode(files)
        runs[bool(raw)]+=1
        if raw:
            assert pack.decode(names,raw)==files
            assert len(raw.encode())<len(ordinary(files).encode())
    assert len(runs)==2
    print("round trips",runs,"rejected",len(rejected))


def ordinary(files):
    return "\n".join(k+"\n"+v for k,v in files.items())


def fixed_requests(count):
    amounts = Counter()
    for seat,setup in drafts.assignments().items():
        if setup["excerpt"]:
            continue
        log=read_log(PRIOR/"sessions"/(seat+".jsonl"))
        for t in TASKS:
            rows=[r for r in log if r["task"]==t]
            old=charge.charge(setup,t,rows,count)
            # Old replies already contain the actual card and diagnostics.
            fresh=[]
            for row in rows:
                text=row["text"]
                if edit.phase(fresh,row["args"])=="card":
                    from present import NOTICE
                    text+="\n"+NOTICE
                elif row["args"][0]=="read":
                    text=response(None,t,dict(setup,packed=True),fresh,row["args"])
                fresh.append(dict(row,text=text))
            alt=charge.charge(setup,t,fresh,count)
            for k in ("charged","card_tokens","read_tokens"):
                amounts["old_"+k]+=old[k]
                amounts["new_"+k]+=alt[k]
    print("fixed #355",dict(amounts))


def sorted_groups(count):
    root=PRIOR.parents[2]
    def git(*args):
        return sp.check_output(["git",*args],cwd=root)
    files=defaultdict(list)
    for name in git("ls-tree","-r","--name-only",CORPUS,"--","compiler").decode().splitlines():
        if name.endswith(".nova"):
            files[str(Path(name).parent)].append(name)
    assert sum(map(len,files.values()))==143
    totals=Counter()
    for folder in sorted(files):
        paths=files[folder]
        for i in range(0,len(paths),8):
            group=paths[i:i+8]
            texts={k:git("show",CORPUS+":"+p).decode() for k,p in zip("abcdefgh",group)}
            plain=ordinary(texts)
            wire=pack.encode(texts)
            a,b=count(plain),count(wire or plain)
            totals.update(groups=1,files=len(texts),changed=int(wire is not None),before=a,after=b,
                          smaller=int(b<a),larger=int(b>a))
    print("tracked",dict(totals))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    audit()
    import tiktoken
    encoder=tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(encoder.encode_ordinary(s))
    fixed_requests(count)
    sorted_groups(count)
