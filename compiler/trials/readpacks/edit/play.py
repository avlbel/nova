"""One logged terminal action. The service never executes the proposed code."""
import fcntl
import json
from pathlib import Path
import sys
import time

START = time.monotonic_ns()

from assignment import COMMAND, INTRO, versions, schedule, card, patch, runpacks

DONE = "записано"
DENIED = "команда не принята"


def instruction(name):
    return INTRO.format(cmd=COMMAND+" "+name)


def position(log):
    phase, index, first = "card", 0, None
    for row in log:
        if row["text"] == DENIED:
            continue
        action, *words = row["args"]
        if action == "card":
            phase = "first"
        elif action == "first":
            phase, first = "final", words[0]
        elif action == "final":
            phase, index, first = "card", index+1, None
    return phase, index, first


def response(name, log, args, check):
    block, order, form = schedule()[name]
    phase, index, first = position(log)
    if not args or index >= 2:
        return DENIED
    task = order[index]
    if phase == "card":
        return card(block, task, form) if args == ["card"] else DENIED
    if args in (["old"], ["new"]):
        return versions(block, task)[args == ["new"]]
    if len(args) != 2 or args[0] != phase:
        return DENIED
    expr = first if args == ["final", "same"] else args[1]
    try:
        text = patch(block, task, expr)
    except ValueError:
        return DENIED
    if phase == "first":
        return check(text)
    return DONE


def read_log(folder, name):
    return [json.loads(row) for row in (folder/(name+".jsonl")).read_text().splitlines()]


def terminal(folder, name, args):
    assert name in schedule()
    with (folder/(name+".jsonl")).open("a") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        log = read_log(folder, name)
        check = lambda src: runpacks.kernels.bench.judge.single(folder/"kit", src)
        reply = response(name, log, args, check)
        end = time.monotonic_ns()
        event = dict(index=len(log), args=args, text=reply, start=START, end=end)
        print(json.dumps(event, ensure_ascii=False), file=out, flush=True)
    print(reply)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    terminal(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3:])
