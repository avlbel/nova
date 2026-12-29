"""Wallet prices and speed for a tagged final operation, next to the original two arms."""
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from route import emit
import tail_meter as m
from tail_meter import tasks,CC,table,save_csv

ARMS = "inplace","value","stock","base","join","route"
COMPILE = 29221,29222
SEEDS = 29223,29224
PREVIOUS = Path(m.__file__).resolve().parent
old_source = m.source


def source(t,files,b,n):
    if n!="route":
        return old_source(t,files,b,n)
    unit = m.p.speed.module(t,files[b])
    code,plan = emit(unit,t,guard=t=="batch")
    assert plan==dict(root="apply_event",leaves={"accept":False,"reject":True},
                      routes=13,lines=578,joined=True,copies=0,fields=1)
    return code+"\n"+m.p.speed.wrapper(t,True),plan


def prior():
    result = {}
    for seed in (29213,29214):
        seen = set()
        for row in table(PREVIOUS/"timings"/f"builds-{seed}.csv"):
            k = row["task"],row["cc"],int(row["block"]),row["name"]
            if k[-1] not in ARMS:
                continue
            assert k not in seen
            seen.add(k)
            record = {key:row[key] for key in (*m.FIELDS,"sha","bytes")}
            assert result.setdefault(k,record)==record
        assert seen=={k for k in keys() if k[-1]!="route"}
    return result


@lru_cache(maxsize=1)
def texts():
    files = m.p.speed.inputs()
    return {(t,b,n):source(t,files,b,n)[0] for t in tasks for b in range(6) for n in ARMS}


@contextmanager
def study():
    with patch.multiple(m,ARMS=ARMS,COMPILE=COMPILE,SEEDS=SEEDS,TRACK=ARMS[3:],
                        DIRECT=("join","base"),CANDIDATE="route",source=source,
                        texts=texts,prior=prior):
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
