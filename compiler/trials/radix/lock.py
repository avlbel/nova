"""Seal the task, positions, true CLI decisions, driver and performance inputs."""
from argparse import ArgumentParser
import json

from cases import ROOT, TASKS, SEED, assignments, canonical, draft, digest, read_log, save, stamp
import contract
from terminal import inspect, card, view
from judge import expected, generate
import native


def requirements(task):
    log = read_log(ROOT/"contracts"/(task+".jsonl"))
    assert 2<=len(log)<=3 and log[-1]["text"]==contract.DONE
    for i,r in enumerate(log):
        assert r["task"]==task and contract.response(task,log[:i],r["args"])==r["text"]
    commands = log[-1]["args"][1].split("|")
    for inputs,output in zip(contract.EXAMPLES[task],commands[1:],strict=True):
        assert list(map(int,output.split()))==list(expected(task,inputs)[:3 if task=="S" else 5])
    return log


def archive(cli=False):
    names = ("cases.py", "contract.py", "terminal.py", "judge.py", "observe.c", "native.py",
             "foreign.py", "driver.c", "PLAN.md", "PROMPT.md", "lock.py", "score.py", "cost.py",
             "PROTOCOL.md", "controls.py", "check_score.py", "check_native.py", "check_foreign.py")
    decisions = {}
    expected_sources = {}
    for pair in range(6):
        for task in TASKS:
            source = draft(task,pair)
            _,data,_ = generate(task,source)
            assert data["reason"]=="same radix"
            if cli:
                assert inspect(source)==data
            decisions[digest(source)] = data
            expected_sources[task+str(pair)] = digest(canonical(task,pair))
    cards = {}
    for seat,setup in assignments().items():
        for task in TASKS:
            reply = decisions[digest(draft(task,setup["pair"]))]
            cards[seat+task] = digest(card(task,view(reply,setup["positions"])))
    return dict(seed=SEED, files={name:digest((ROOT/name).read_bytes()) for name in names},
                contracts={task:stamp(requirements(task)) for task in TASKS},
                seats=assignments(True), drafts=decisions, correct=expected_sources, cards=cards,
                inputs={str(s):[r for _,r in native.inputs(s).values()]
                        for s in (native.PILOT,*native.SEEDS)},
                pilot=digest((ROOT/"pilot"/"env.json").read_bytes()))


def verify():
    data = json.loads((ROOT/"sealed.json").read_text())
    assert data == archive()
    return data


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--seal",action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    native.replay(ROOT/"pilot",native.PILOT)
    if args.seal:
        assert not list((ROOT/"sessions").glob("*.jsonl"))
        save(ROOT/"sealed.json",archive(True))
    verify()
    print("verified conditions")
