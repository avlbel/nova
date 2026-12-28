"""Private acceptance model and cross-compiler execution on restricted expression edits."""
import argparse
from array import array
from functools import lru_cache
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import signal
import subprocess as sp
import sys
import tempfile

from cases import (ROOT, MAX, TASKS, SEED, assignments, checked_kit, manifest, stamp, digest,
                   correct, read_log, expected, save, draft, render, BROKEN)
import contract
from terminal import single, batch, complete, card, allowed, patch
sys.path.insert(0, str(ROOT.parents[1]))
from compiler01 import Compiler, Error

DRIVER = (ROOT/"observe.c").read_text()
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]


def vectors():
    yield [2,1], 2, 2
    yield [3,0], 1, 2
    words = [0,1,2,MAX]
    for n in range(5):
        for xs in product(words, repeat=n):
            for m, k in product(range(6), words):
                yield xs, m, k
    rng = Random(SEED)
    for n in (5, 15, 16, 31, 32, 63, 64, 127, 128, 511):
        for k in (0, 1, MAX, 2**32-1, 2**32):
            xs = [rng.choice([0, k, MAX, (k-1)&MAX, (k+1)&MAX, rng.getrandbits(64)])
                  for _ in range(n)]
            for m in (1, n-1, n, n+1):
                yield xs, m, k
    for v in words:
        for k in words:
            yield [v]*512, 512, k


@lru_cache(maxsize=16)
def packet(task, index):
    buf = array("Q")
    count = 0
    for xs, m, k in vectors():
        ys = expected(task, index, xs, m, k)
        assert len(ys) == min(len(xs), m)
        buf.extend([len(xs), m, k, *xs, *ys])
        count += 1
    return buf.tobytes(), count


def generate(kit, mode, text):
    if mode == "nova":
        try:
            return Compiler(text, compact=True).build(True)
        except Error:
            return None
    assert mode == "b4"
    status = single(kit, text)
    p = sp.run(["bash", kit/"c11.sh", "--diagnostics=json"], input=text.encode(),
               capture_output=True, timeout=30)
    if status != "0":
        assert p.returncode==2 and not p.stdout and p.stderr == (status+"\n").encode()
        return None
    assert p.returncode==0 and not p.stderr and p.stdout
    return p.stdout.decode()


def execute(task, index, unit, san):
    symbol = ("edge" if task=="E" else "run")+str(index)
    data, count = packet(task, index)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"probe"
        sp.run(["gcc", "-O2", "-std=c11", *(SAN if san else []), "-x", "c","-", "-o",path],
               input=(unit+"\n"+DRIVER.replace("CALL", symbol)).encode(), check=True, timeout=30)
        p = sp.run([path], input=data, capture_output=True, timeout=15,
                   env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    if p.returncode == -signal.SIGABRT and b": Nova trap: " in p.stderr:
        assert not p.stdout and p.stderr.count(b"\n")==1
        return dict(status="trap", reason=p.stderr.decode().strip())
    assert p.returncode in (0,3) and not p.stderr, (task,index,p.returncode,p.stderr[:280])
    n = int(p.stdout)
    assert n == count if p.returncode==0 else 0 <= n < count
    return dict(status="wrong" if p.returncode else "ok", index=n)


def grade(kit, task, i, text, san=False):
    reply = single(kit, text)
    a, b = [generate(kit, mode, text) for mode in ("b4","nova")]
    assert (a is None) == (b is None) == (reply!="0")
    if a is None:
        return dict(status="rejected", diagnostic=json.loads(reply))
    x, y = [execute(task, i, unit, san) for unit in (a,b)]
    assert x == y, (task, i, x, y)
    return x


def requirements(task):
    log = read_log(ROOT/"contracts"/(task+".jsonl"))
    assert 2 <= len(log) <= 3
    for i, row in enumerate(log):
        assert row["task"] == task and row["text"] == contract.response(task, log[:i], row["args"])
    assert log[-1]["text"] == "записано"
    picks = [contract.TABLE[task][int(v)] for v in log[-1]["args"][1]]
    assert picks == list(range(8))
    return dict(picks=picks, hash=stamp(log))


def seal(kit_hash):
    import native
    names = ("cases.py", "contract.py", "terminal.py", "judge.py", "observe.c",
             "native.py", "driver.c", "foreign.py")
    return dict(seed=SEED, kit=kit_hash, files={n:digest((ROOT/n).read_bytes()) for n in names},
                seats=assignments(), requirements={m:requirements(m) for m in TASKS},
                before={m:stamp(complete(draft(m),m)) for m in TASKS},
                expected={m:stamp(correct(m)) for m in TASKS},
                cards={s:{m:digest(card(m,setup)) for m in TASKS} for s, setup in assignments().items()},
                observations={m:[digest(packet(m,i)[0]) for i in range(8)] for m in TASKS},
                performance={str(s): [r for _, _, r in native.inputs(s).values()] for s in native.SEEDS})


def verify():
    locked = json.loads((ROOT/"sealed.json").read_text())
    assert locked == seal(locked["kit"])


def check(kit, san):
    count = 0
    for task in TASKS:
        work = draft(task)
        bad = complete(work,task)
        good = correct(task)
        assert batch(kit, good)==["0"]*8
        statuses = batch(kit, bad)
        assert statuses == [single(kit,t) for t in bad]
        assert [i for i, v in enumerate(statuses) if v!="0"] == ([2,7] if task=="E" else [0,2,4,7])
        for texts in (good,bad):
            for i, text in enumerate(texts):
                g = grade(kit, task, i, text, san)
                if texts is good or i!=5 and statuses[i]=="0":
                    assert g["status"]=="ok"
                elif i!=5:
                    assert g["status"]=="rejected"
                elif task=="E":
                    assert g == dict(status="wrong",index=0)
                else:
                    assert g["status"]=="trap" and "index out of range" in g["reason"]
                count += 1
        pair = 2 if task=="E" else 4
        work[pair]["W"] = "i < xs.len && i < dst.len"
        half = render(task, pair, work[pair])
        assert single(kit, half) not in ("0", statuses[pair])
        moved = json.loads(single(kit, "\n"+half))
        row, col = map(int, json.loads(single(kit,half))["pos"].split(":"))
        assert moved["pos"]==f"{row+1}:{col}"
        for user in assignments().values():
            order = user["keys"][task]
            code = ";".join("abcdefgh"[order.index(i)] + key + "=" + fixed(task, i, key)
                            for i,key in BROKEN[task])
            assert complete(patch(task,order,code),task)==good
    print("verified",count,"module occurrences, inputs per admitted library",packet("E",0)[1])


def fixed(task, index, key):
    from cases import slots
    return slots(task, index, False)[key]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--seal", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.seal or args.sanitize) and not args.kit:
        parser.error("keep assertions, use --kit")
    if args.seal:
        data = seal(manifest(args.kit))
        check(args.kit, args.sanitize)
        save(ROOT/"sealed.json",data)
    else:
        verify()
        if args.kit:
            checked_kit(args.kit)
            check(args.kit,args.sanitize)
    print("conditions verified")
