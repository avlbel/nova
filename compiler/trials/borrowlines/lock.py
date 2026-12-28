"""Audit the fixed protocol, original snapshots, observations and presentation."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch as override

from common import (ROOT, TASKS, SEEDS, NAMES, checked_kit, stamp, read_log, digest,
                    single, batch, save, DONE)
from drafts import (assignments, state, expression, reference, FAILED, blocks, complete, correct)
import bench
import edit
import prepare


def cover(task):
    log = read_log(ROOT/"contracts"/(task+".jsonl"))
    assert 2 <= len(log) <= 3
    for i, row in enumerate(log):
        assert prepare.response(task, log[:i], row["args"]) == row["text"]
        assert (i==len(log)-1) == (row["text"]==DONE)
    assert log[-1]["args"]==["submit", prepare.ANSWER[task]]
    return stamp(log)


def probe(task, kit):
    current = complete(task, blocks(task))
    replies = batch(kit, current)
    for i, text in enumerate(current):
        assert single(kit,text) == replies[i]
        if i not in FAILED[task]:
            assert replies[i]=="0"
            continue
        token = state(task,i)
        line = "        "+expression(task,i)
        for nl in ("\n","\r\n"):
            for extra in ("", "// 🟢\tПоток\n\n"):
                program = (extra+text).replace("\n", nl)
                reply = single(kit, program)
                assert edit.snippet(program, reply) == line
                site = json.loads(reply)
                assert site["code"] == "B4_BORROW"
                a,b = site["span"]
                assert program.encode()[a:b].decode() == token
                for corrupt in (dict(pos="1:1"), dict(span=[a-1,b]), dict(span=[a,a])):
                    try:
                        edit.snippet(program, json.dumps(site|corrupt))
                    except ValueError:
                        continue
                    raise AssertionError(corrupt)
        bound = "let saved="+token+"[0]"
        # Partial fixes must move the diagnosis to the edited snapshot.
        half = blocks(task)
        half[i] = [bound, expression(task,i,before="saved")]
        edited = complete(task, half)[i]
        reply = single(kit, edited)
        assert edit.snippet(edited, reply)=="        "+half[i][-1]
        a,b = json.loads(reply)["span"]
        assert edited.encode()[a:b]==b"dst"
        for lines in (reference(task,i), [*reference(task,i)[:-1],
                                          expression(task,i,"p","old","old")]):
            edit.extraction(task,i,lines)
        for invalid in ("let x=i", "let x=xs[i-1]", "let x=0", "let x=step9()",
                        "let x=dst[i-1] //", "let x=xs[i]|return x", "let x=xs[i]"):
            try:
                edit.extraction(task,i,[*invalid.split("|"),expression(task,i)])
            except ValueError:
                continue
            raise AssertionError(invalid)
    return replies


def facts(kit=None):
    if kit:
        replies = {t:probe(t,kit) for t in TASKS}
    else:
        replies = json.loads((ROOT/"conditions.json").read_text())["replies"]
    seats = assignments()
    cards = {}
    bench.configure()
    for task in TASKS:
        draft = complete(task, blocks(task))
        answer = dict(zip(draft,replies[task],strict=True))
        for seat, setup in seats.items():
            order = setup["keys"][task]
            example = ";".join(k+":"+"|".join(reference(task,i))
                               for k,i in zip(NAMES,order) if i in FAILED[task])
            assert complete(task,edit.patch(task,order,example)) == correct(task)
            with override("edit.batch", lambda _,xs: [answer[x] for x in xs]):
                text = edit.response(None,task,setup,[],["card"])
            if kit:
                assert edit.response(kit,task,setup,[],["card"])==text
            cards[task+seat]=digest(text)
    files = ("PLAN.md", "PROMPT.md", "common.py", "prepare.py", "drafts.py", "bench.py",
             "model.py", "recurrence.py", "edit.py", "pilot.py", "reference.json", "sealed.json",
             "../bundle/cases.py", "../bundle/native.py", "../bundle/driver.c",
             "../bundle/observe.c", "../bundle/foreign.py", "../bundle/terminal.py",
             "../bundle/judge.py")
    return dict(files={n:digest((ROOT/n).read_bytes()) for n in files},
                terms={t:cover(t) for t in TASKS}, seats=seats, cards=cards, replies=replies,
                original={t:stamp(complete(t,blocks(t))) for t in TASKS},
                answers={t:[digest(bench.model.packet(t,j)[0]) for j in range(8)] for t in TASKS},
                inputs={str(s):[r for _,_,r in bench.native.inputs(s).values()] for s in SEEDS})


def verify(kit=None):
    assert json.loads((ROOT/"conditions.json").read_text())==facts(kit)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.seal and not args.kit:
        parser.error("keep assertions, use --kit for --seal")
    if args.kit:
        checked_kit(args.kit)
    if args.seal:
        save(ROOT/"conditions.json", facts(args.kit))
    verify()
    if args.kit and not args.seal:
        verify(args.kit)
    print("conditions verified")
