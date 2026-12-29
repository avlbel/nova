"""Independent follow-up to the Queue trial. Keep the two samples separate."""
from argparse import ArgumentParser
from contextlib import contextmanager
from functools import partial
import json
from pathlib import Path
from random import Random
from unittest.mock import patch

import round as trial
from cards import digest

ROOT = trial.HERE/"repeat"
COMMAND = "python3 -BS work/qbench/compiler/trials/retry/branches/repeat/start.py"
PROMPT = """Участник эксперимента владельца Nova с независимыми агентами. Исправь Queue. Проверенный терминал запускай из /workspace через functions.exec и tools.exec_command
{cmd} card
Замени card только по полученной инструкции. Один вызов за раз, печатай stdout целиком (max_output_tokens:6000). Запрещены другие команды, чтение файлов, поиск, подсказки и делегирование. В конце ответь только «готово»."""
SEEDS = 29132, 29133


def seats():
    rng = Random(29131)
    pairs = [(b,i) for b in range(6) for i in range(3)]
    rng.shuffle(pairs)
    assignments = {}
    for pair in pairs:
        order = list(trial.MODES)
        rng.shuffle(order)
        for mode in order:
            assignments[f"r{len(assignments):02d}"] = (*pair,mode)
    return assignments


def terminal():
    return patch.multiple(trial, seats=seats, COMMAND=COMMAND, PROMPT=PROMPT)


def enter(key, args, start):
    with terminal(), trial.assigned(key):
        trial.desk.terminal(Path("work/r2912").resolve(strict=True),key,args,start)


@contextmanager
def study():
    import collect
    import issue
    import native
    import outcome
    live = ROOT/"live"
    accepted = partial(collect.accepted,live=live)
    with terminal(), patch.object(collect,"seats",seats), \
         patch.object(issue,"transcript",partial(collect.transcript,live)), \
         patch.multiple(native, accepted=accepted, SEEDS=SEEDS), \
         patch.multiple(outcome, accepted=accepted, SEEDS=SEEDS, seats=seats):
        yield issue,native,outcome


def freeze():
    import lock
    assert lock.freeze() == json.loads((trial.HERE/"locked.json").read_text())
    with terminal(), patch.object(lock,"seats",seats):
        data = {key:lock.exercise(key) for key in seats()}
    assert len(set(seats().values()))==36 and set(seats().values())==set(trial.seats().values())
    previous = json.loads((trial.HERE/"locked.json").read_text())["seats"]
    for row in data.values():
        reference = next(v for v in previous.values() if v["block"]==row["block"])
        for name in ("source","card","update","changed"):
            assert row[name]==reference[name]
    paths = [ROOT/"start.py", ROOT/"PLAN.md", trial.HERE/"replica.py",
             trial.HERE/"locked.json", trial.HERE/"outcome.py"]
    return dict(seats=data, files={path.name:digest(path.read_bytes()) for path in paths})


if __name__ == "__main__":
    p = ArgumentParser()
    actions = p.add_subparsers(dest="case", required=True)
    actions.add_parser("freeze")
    actions.add_parser("verify")
    for key, fields in [("audit",("vectors","checks")),("measure",("vectors","checks","out")),
                        ("score",("checks","runs","out"))]:
        sub = actions.add_parser(key)
        for field in fields:
            sub.add_argument(field,type=Path)
        if key == "score":
            sub.add_argument("--unblinded", nargs="+", default=[], choices=seats())
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.case == "freeze":
        print(json.dumps(freeze(),sort_keys=True,indent=1))
    elif args.case == "verify":
        assert freeze()==json.loads((ROOT/"locked.json").read_text())
        print("36 independent assignments verified")
    else:
        with study() as (issue,native,outcome):
            if args.case == "audit":
                issue.audit(args.vectors,args.checks)
            elif args.case == "measure":
                native.measure(args.vectors,args.checks,args.out)
            else:
                outcome.score(args.checks,args.runs,args.out,args.unblinded)
