"""Public terminal: only cards, named bodies and one irreversible answer per problem."""
import argparse
import json
from pathlib import Path
import time

from cases import root, case, schedule

RULES = """Верни прежнее тело ровно одной функции. Требования на входах 0..2047 для всех четырёх выходов даны ниже. Путь до правки, если указан, показывает только достижимость. Для чтения тел команда show имя [имя ...] до шести вызовов. Ответ fix имя или fix skip. Ответ один, без обратной связи. Далее card для второй задачи."""
DONE = "записано"


def card(pair, task, enabled, wide=False):
    old, _, spec, _ = case(pair, task, wide)
    reports = json.loads((root(wide) / "reports.json").read_text())
    return prompt(old, spec, RULES, reports[str(pair)+task][int(enabled)])


def prompt(old, spec, rules, report):
    lines = [rules, "Имена " + " ".join(old)]
    for row in spec["checks"]:
        instruction = "сохранить всё"
        if "change" in row:
            x, a, b = row["change"]
            instruction = f"только на {x} изменить {a} на {b}, остальные сохранить"
        lines.append(row["entry"] + " " + instruction)
    lines += ["Проверка текущей версии на 0..31", report]
    return "\n".join(lines)


def response(seat, log, words, wide=False):
    def submit(command, old):
        return len(command) == 2 and (command[1] in old or command[1] == "skip")

    return issue(schedule(wide)[seat], log, words, lambda p,t: case(p,t,wide),
                 lambda p,t,enabled: card(p,t,enabled,wide), submit)


def issue(setup, log, words, fixture, question, allowed):
    index = sum(row["command"].startswith("fix ") for row in log)
    if index >= 2:
        raise ValueError("finished")
    pair, task = setup["pair"], setup["order"][index]
    old, new = fixture(pair, task)[:2]
    if words == ["card"]:
        if log and not log[-1]["command"].startswith("fix "):
            raise ValueError("card already issued")
        return task, question(pair, task, setup.get("related", setup.get("paths")))
    if not log or log[-1]["command"].startswith("fix "):
        raise ValueError("use card")
    if words and words[0] == "fix" and allowed(words, old):
        return task, DONE
    if len(words) > 1 and words[0] == "show" and set(words[1:]) <= old.keys():
        if sum(r["task"] == task and r["command"].startswith("show ") for r in log) >= 6:
            raise ValueError("use fix")
        lines = []
        for name in words[1:]:
            status = "без изменений" if old[name] == new[name] else "было " + old[name]
            lines.append(f"{name}(x:usize)->usize  {status}\nсейчас {new[name]}")
        return task, "\n".join(lines)
    raise ValueError("invalid command")


def replay(seat, log, wide=False, answer=response):
    previous = []
    for row in log:
        task, output = answer(seat, previous, row["command"].split(), wide)
        assert (task, output) == (row["task"], row["output"])
        previous.append(row)
    return previous


def main(wide=False, answer=response):
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("seat", choices=tuple(schedule(wide)))
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    file = args.folder / (args.seat + ".jsonl")
    log = [] if not file.exists() else [json.loads(r) for r in file.read_text().splitlines()]
    task, output = answer(args.seat, replay(args.seat, log, wide, answer), args.command, wide)
    row = dict(task=task, command=" ".join(args.command), output=output, time_ns=time.time_ns())
    with file.open("a") as save:
        print(json.dumps(row, ensure_ascii=False), file=save)
    print(output)


if __name__ == "__main__":
    main()
