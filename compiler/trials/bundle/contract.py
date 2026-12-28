"""One independent translation of the requirements per family."""
from pathlib import Path
import sys

from cases import TASKS, DESCRIPTIONS, RULES, read_log, event

TABLE = {"E": (5, 1, 7, 0, 4, 2, 6, 3), "R": (2, 5, 4, 6, 3, 0, 7, 1)}


def card(task):
    return "\n".join([
        "Подбери формальную таблицу условий. Для каждого из восьми описаний нужен номер одного "
        "предиката. prev предыдущее слово, cur текущее, limit порог. Все значения usize.",
        *[f"{i+1}. {desc}" for i, desc in enumerate(DESCRIPTIONS[task])],
        *[f"{i} {RULES[task][j]}" for i, j in enumerate(TABLE[task])],
        "Сдай восемь цифр подряд в порядке описаний командой submit ЦИФРЫ. "
        "При отказе можно сделать ещё одну попытку."])


def matches(task, digits):
    return digits == "".join(str(TABLE[task].index(i)) for i in range(8))


def response(task, log, args):
    if not log and args == ["card"]:
        return card(task)
    if 1 <= len(log) <= 2 and log[0]["args"] == ["card"] and len(args)==2 and args[0]=="submit":
        return "записано" if matches(task, args[1]) else "расхождение"
    return "недоступно"


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)<4 or sys.argv[2] not in tuple(TASKS):
        raise SystemExit("use folder, task, action")
    task = sys.argv[2]
    path = Path(sys.argv[1])/(task+".jsonl")
    log = read_log(path)
    if len(log)>=3 or any(r["text"]=="записано" for r in log):
        raise SystemExit("finished")
    event(path, task, sys.argv[3:], lambda rows: response(task, rows, sys.argv[3:]))
