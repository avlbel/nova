"""Repeat the two Wallet loops, keeping word as the direct control."""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from bound import emit
import word_meter as prev
from route_meter import tasks,CC,table,save_csv,m

ARMS = "inplace","value","stock","join","word","bound"
COMPILE = 29261,29262
SEEDS = 29263,29264
PREVIOUS = Path(prev.__file__).resolve().parent


def source(t,files,b,n):
    if n!="bound":
        return prev.source(t,files,b,n)
    unit = m.p.speed.module(t,files[b])
    code,plan = emit(unit,t,guard=t=="batch")
    assert plan["fields"]==["accepted","days","errors","expirations","issued","streak"]
    assert plan["removed"]==6 and plan["saved_fields"]==1 and plan["copies"]==0
    assert plan["lines"]==571 and plan["sentinel"]==0 and plan["sites"]==27
    return code+"\n"+m.p.speed.wrapper(t,True),plan


def prior():
    return prev.history(PREVIOUS,prev.SEEDS,ARMS,keys(),"bound")


@lru_cache(maxsize=1)
def texts():
    files = m.p.speed.inputs()
    return {(t,b,n):source(t,files,b,n)[0] for t in tasks for b in range(6) for n in ARMS}


@contextmanager
def study():
    with patch.multiple(m,ARMS=ARMS,COMPILE=COMPILE,SEEDS=SEEDS,TRACK=ARMS[3:],
                        DIRECT=("word","join"),CANDIDATE="bound",COUNT=24,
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
