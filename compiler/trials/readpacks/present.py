"""One controlled change to #355: group identical requested lines when it saves bytes."""
import argparse
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"borrowlines"))
from common import TASKS, DENIED, DONE, checked_kit, event, read_log
import drafts
import edit
import pack

SEED = 201810
PLAIN = edit.response
NOTICE = ("При read нескольких файлов возможны блоки. После @* идут общие строки, "
          "после @ab строки только для a и b, аналогично для других имён. "
          "Для каждого файла соедини его блоки по порядку. read a всегда даёт весь файл.")


def seats():
    rng = Random(SEED)
    group = []
    for p in range(6):
        keys = {task:rng.sample(range(8),8) for task in TASKS}
        for packed in (False,True):
            group.append(dict(pair=p,order="RE" if p%2 else "ER",packed=packed,keys=keys))
    rng.shuffle(group)
    return {f"p{i:02d}":a for i,a in enumerate(group)}


def response(kit,task,setup,log,args):
    plain = PLAIN(kit,task,dict(setup,excerpt=False),log,args)
    if not setup["packed"] or plain==DENIED:
        return plain
    op = edit.phase(log,args)
    if op=="card":
        return plain+"\n"+NOTICE
    if op=="read" and len(args)>2:
        order=setup["keys"][task]
        source=drafts.complete(task,edit.snapshot(task,order,log))
        texts={k:source[order[edit.NAMES.index(k)]] for k in args[1:]}
        assert plain=="\n".join(k+"\n"+s for k,s in texts.items())
        return pack.encode(texts) or plain
    return plain


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("kit",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("seat",choices=seats())
    parser.add_argument("args",nargs=argparse.REMAINDER)
    opts=parser.parse_args()
    if not __debug__ or not opts.args:
        parser.error("keep assertions, supply command")
    checked_kit(opts.kit)
    path=opts.folder/(opts.seat+".jsonl")
    setup=seats()[opts.seat]
    index=sum(r["text"]==DONE for r in read_log(path))
    if index>=2:
        parser.error("finished")
    task=setup["order"][index]
    event(path,task,opts.args,lambda log:response(opts.kit,task,setup,
          [r for r in log if r["task"]==task],opts.args))
