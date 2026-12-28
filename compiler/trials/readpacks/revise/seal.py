"""Freeze assignments, semantic probes, initial generator, and native samples before enrollment."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from revision import (BLOCKS, FORMS, HERE, SEED, MARK, expression, factors, patch,
                      prior, role, runpacks, schedule, seen, rcs, source, versions)
from task_cli import DENIED, instruction, response

JUDGE = runpacks.kernels.bench.judge
SEEDS = (28222,28223)


def serialize(data):
    return json.dumps(data,ensure_ascii=False,indent=2)+"\n"


def text_id(text):
    return seen.digest(text.encode())


def verify_balance():
    assert len(schedule()) == len(FORMS)*len(BLOCKS) == 24
    for task in "ER":
        assert sorted(role(block,task)[0] for block in BLOCKS)==list(BLOCKS)
        for stale in (0,1):
            shifts = Counter()
            for block in BLOCKS:
                if factors(block,task)==(stale,1):
                    _,old,new = role(block,task)
                    shifts[old.index(new[0])]+=1
            assert shifts=={1:1,2:1}
    for mode in FORMS:
        counts = Counter()
        for block,order,form in schedule().values():
            if mode==form:
                for t in order:
                    counts[order,t,*factors(block,t)] += 1
        assert len(counts)==16 and set(counts.values())=={1}


def controls(block,t):
    a,b,c = versions(block,t)
    i,before,after = role(block,t)
    stale,p = factors(block,t)
    assert (a!=b)==bool(stale) and len(a.encode())==len(b.encode())
    assert (before!=after)==bool(p)
    assert (before.index("old")!=after.index("old"))==bool(p)
    script = prior.rcs(b.encode(),c.encode())
    assert script==rcs._diff(b.encode(),c.encode())
    target = c.encode()
    assert rcs._restore(b.encode(),script,len(target))==target
    naive = rcs._restore(a.encode(),script,len(target))
    alternative = source(t,i,before,MARK,False).encode()
    assert naive==(alternative if stale else target)
    if stale:
        assert script==prior.rcs(a.encode(),alternative)
    assert (naive!=target)==bool(stale and p)
    token = text_id(a)
    wire = seen.reply(token,b.encode(),target)
    assert wire.startswith(b"STALE " if stale else b"RCS ")
    assert seen.decode(wire,a.encode(),token)==target
    if stale:
        # The sender could also be given B's digest instead of A's.
        later = seen.reply(text_id(b),b.encode(),target)
        assert later.startswith(b"RCS ")
        try:
            seen.decode(later,a.encode(),text_id(b))
        except ValueError:
            pass
        else:
            raise AssertionError("unmatched delta accepted")
    return dict(library=i,order=before,next=after,stale=stale,changed=p,
                versions=list(map(text_id,(a,b,c))),script=seen.digest(script),
                wire=seen.digest(wire),naive=seen.digest(naive))


def cards():
    table = {}
    for seat,(block,order,form) in schedule().items():
        history = []
        def send(*args):
            result = response(seat,history,list(args),None)
            history.append(dict(args=list(args),text=result))
            return result
        card = send("card")
        assert card!=DENIED
        if form=="seen":
            assert send("update","x"*64)==DENIED
            mismatch = send("update",text_id("foreign"))
            c = versions(block,order[0])[2]
            assert mismatch.endswith(f"STALE {len(c.encode())} {text_id(c)}\n"+c)
        for t in order:
            # Synthesize the prefix of this seat's earlier conversation.
            history = [{"args":["final","same"],"text":"done"}]*order.index(t)
            old = send("card")
            args = [text_id(versions(block,t)[0])] if form=="seen" else []
            new = send("update",*args)
            assert old!=DENIED and new!=DENIED
            assert send("old")==versions(block,t)[0] and send("new")==versions(block,t)[2]
            table[seat+"-"+t] = [text_id(old),text_id(new)]
    return table


def frozen():
    verify_balance()
    kit = json.loads((runpacks.HERE/"sealed.json").read_text())["kit"]
    tasks = {f"{g}-{t}":controls(g,t) for g in BLOCKS for t in "ER"}
    files = ("PLAN.md","revision.py","seal.py","task_cli.py","../seen.py","../rcs_packet.py",
             "../edit/assignment.py","../edit/speed.py","../runpacks.py")
    return dict(seed=SEED,seats=schedule(),instructions={s:instruction(s) for s in schedule()},
                cards=cards(),tasks=tasks,kit=kit,
                files={f:seen.digest((HERE/f).read_bytes()) for f in files},
                packets={f"{t}{i}":seen.digest(JUDGE.packet(t,i)[0]) for i in BLOCKS for t in "ER"},
                inputs={s:[row for _,_,row in runpacks.native.inputs(s).values()] for s in SEEDS})


def probes(kit):
    assert runpacks.native.checked_kit(kit) == json.loads((runpacks.HERE/"sealed.json").read_text())["kit"]
    table = {}
    for block in BLOCKS:
        for t in "ER":
            i,before,after = role(block,t)
            _,changed = factors(block,t)
            a,b,c = versions(block,t)
            other = after[1:]+after[:1]
            cases = dict(a=a,b=b,c=c,target=patch(block,t,expression(t,i+2,after)),
                         copied=patch(block,t,expression(t,i+2,before)),
                         order=patch(block,t,expression(t,i+2,other)),
                         weight=patch(block,t,expression(t,i+3,after)))
            results = {}
            for name,text in cases.items():
                answer = JUDGE.grade(kit,t,i,text)
                ok = name=="target" or (name=="copied" and not changed)
                assert answer["status"]==("ok" if ok else "wrong"), (block,t,name,answer)
                results[name]=answer["index"]
            table[f"{block}-{t}"] = results
            print(block,t,results,flush=True)
    return table


def verify():
    data = json.loads((HERE/"locked.json").read_text())
    assert data["frozen"]==json.loads(serialize(frozen()))
    return data["probes"]


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path)
    p.add_argument("--new",action="store_true")
    args=p.parse_args()
    if not __debug__ or (args.new and not args.kit):
        p.error("keep assertions, pair --new with --kit")
    if args.new:
        data = dict(frozen=frozen(),probes=probes(args.kit.resolve()))
        with (HERE/"locked.json").open("x") as stream:
            stream.write(serialize(data))
    expected = verify()
    if args.kit and not args.new:
        assert probes(args.kit.resolve())==expected
    print("verified 24 sessions, 48 tasks, 2 native seeds")
