"""A read-only task, except for appending the exact actions to a local log."""
import fcntl
import json
from pathlib import Path
import sys
import time

START = time.monotonic_ns()
HERE = Path(__file__).resolve().parent
DENIED = "команда не принята"
PROMPT = ("Вы независимый участник эксперимента. Через functions.exec выполните команду "
          "{base} old с max_output_tokens:10000, выведите весь output через text. "
          "Затем вызывайте только {base} с аргументами по карточке таким же способом. "
          "Каждый вызов отдельно. Другие команды, программы, инструменты и обработка "
          "скриптами запрещены. Ответьте только запрошенным JSON.")


def command(name):
    return "python3 -BS work/retained/ask.py " + name


def instruction(name):
    return PROMPT.format(base=command(name))


def step(card, phase, args):
    order = [("old",["old"]),("update",card["action"]),("again",["again"])]
    if not 0 <= phase < len(order) or order[phase][1]!=args:
        return DENIED
    return card[order[phase][0]]


def main(name,*args):
    with (HERE/"test.json").open() as f:
        card = json.load(f)[name]
    with (HERE/"logs"/(name+".jsonl")).open("a+") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        stream.seek(0)
        rows = [json.loads(s) for s in stream]
        phase = sum(r["ok"] for r in rows)
        result = step(card,phase,list(args))
        event = dict(args=args,ok=result!=DENIED,ns=time.monotonic_ns()-START)
        print(json.dumps(event), file=stream,flush=True)
    sys.stdout.buffer.write(result.encode()+b"\n")


if __name__=="__main__":
    main(*sys.argv[1:])
