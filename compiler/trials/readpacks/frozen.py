"""Fix the new presentation, reuse the old, verified answers without leaking them."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

from present import HERE, SEED, seats, response, drafts, edit
from common import ROOT as PRIOR, TASKS, NAMES, digest, stamp, save, checked_kit
import lock
import runpacks


def facts(kit=None):
    lock.verify(kit)
    archive=json.loads((PRIOR/"conditions.json").read_text())
    cards, reads = {}, {}
    for task in TASKS:
        draft=drafts.complete(task,drafts.blocks(task))
        assert stamp(draft)==archive["original"][task]
        lookup=dict(zip(draft,archive["replies"][task],strict=True))
        for seat,setup in seats().items():
            args=None,task,setup,[],["card"]
            with patch.object(edit,"batch",lambda _,ss:[lookup[s] for s in ss]):
                card=response(*args)
            if kit:
                assert response(kit,*args[1:])==card
            cards[task+seat]=digest(card)
            selected=[n for n,i in zip(NAMES,setup["keys"][task]) if lookup[draft[i]]!="0"]
            read=response(None,task,setup,[dict(args=["card"],text=card)],["read",*selected])
            reads[task+seat]=digest(read)
    files=("PLAN.md","PROMPT.md","pack.py","present.py","screen.py","runpacks.py","grade.py",
           "sealed.json","../borrowlines/conditions.json","../borrowlines/charge.py",
           "../borrowlines/assess.py","../borrowlines/report.py","../../versus_c/divflow/kernels.py",
           "../../versus_c/divflow/scale.h")
    return dict(seed=SEED,files={n:digest((HERE/n).read_bytes()) for n in files},
                terms=archive["terms"],assignments=seats(),cards=cards,standard_reads=reads,
                inputs={str(s):[r for _,_,r in runpacks.native.inputs(s).values()]
                        for s in runpacks.SEEDS})


def verify(kit=None):
    if kit:
        checked_kit(kit)
    assert json.loads((HERE/"locked.json").read_text())==facts(kit)


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("--kit",type=Path)
    parser.add_argument("--seal",action="store_true")
    args=parser.parse_args()
    if not __debug__ or args.seal and not args.kit:
        parser.error("keep assertions, use --kit for --seal")
    if args.seal:
        checked_kit(args.kit)
        save(HERE/"locked.json",facts(args.kit))
    verify(None if args.seal else args.kit)
    print("verified conditions")
