"""Run the Wallet comparison using the same two compilers and both original C controls."""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from word import emit
import route_meter as prev
from route_meter import tasks,CC,table,save_csv,m

ARMS = "inplace","value","stock","join","route","word"
COMPILE = 29241,29242
SEEDS = 29243,29244
PREVIOUS = Path(prev.__file__).resolve().parent


def source(t,files,b,n):
    if n!="word":
        return prev.source(t,files,b,n)
    unit = m.p.speed.module(t,files[b])
    code,plan = emit(unit,t,guard=t=="batch")
    assert plan==dict(root="apply_event",leaves={"accept":False,"reject":True},
                      routes=13,lines=577,joined=True,copies=0,fields=1,
                      sentinel=0,codes=list(range(1,14)),sites=27,plain=12)
    return code+"\n"+m.p.speed.wrapper(t,True),plan


def prior():
    return history(PREVIOUS,prev.SEEDS,ARMS,keys(),"word")


def history(folder,seeds,arms,expected,candidate):
    result = {}
    for seed in seeds:
        seen = set()
        for row in table(folder/"timings"/f"builds-{seed}.csv"):
            k = row["task"],row["cc"],int(row["block"]),row["name"]
            if k[-1] not in arms:
                continue
            assert k not in seen
            seen.add(k)
            record = {key:row[key] for key in (*m.FIELDS,"sha","bytes")}
            assert result.setdefault(k,record)==record
        assert seen=={k for k in expected if k[-1]!=candidate}
    return result


@lru_cache(maxsize=1)
def texts():
    files = m.p.speed.inputs()
    return {(t,b,n):source(t,files,b,n)[0] for t in tasks for b in range(6) for n in ARMS}


@contextmanager
def study():
    with patch.multiple(m,ARMS=ARMS,COMPILE=COMPILE,SEEDS=SEEDS,TRACK=ARMS[3:],
                        DIRECT=("route","join"),CANDIDATE="word",COUNT=48,
                        source=source,texts=texts,prior=prior):
        yield


def keys():
    with study():
        return m.keys()


def schedule(seed):
    with study():
        yield from m.schedule(seed)


def orders(seed):
    with study():
        yield from m.orders(seed)


def reference(folder):
    with study():
        return m.reference(folder)


def verify(item):
    with study():
        m.verify_one(item)


if __name__=="__main__":
    with study():
        m.main(worker=verify)
