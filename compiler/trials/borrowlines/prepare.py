"""One independent transcription of each family's common contract."""
import sys
from pathlib import Path

from common import TASKS, event, read_log, DONE

SPEC = {
    "E": "Для выхода прибавь к прежнему состоянию новое, умноженное на k.",
    "R": "Для выхода умножь прежнее состояние на k и прибавь x и новое состояние."
}
FORMULA = {"E": "(old+s*k)%m", "R": "(old*k+x+s)%m"}
ANSWER = {t: "limit%65519+2;xs[0]%m;(old+x+p)%m;"+FORMULA[t] for t in TASKS}


def card(task):
    return (
        "Запиши требования для обработки потока. m на два больше остатка limit по модулю 65519. "
        "Первый выход — остаток xs[0] по m. С позиции 1 даны прежнее состояние old, "
        "текущий остаток x и предыдущий выход p. Новое состояние s — остаток по m "
        "суммы old, x и p. "+SPEC[task]+" Результат тоже взять по модулю m. "
        "Сдай submit 'модуль;первый выход;новое состояние;выход шага'. "
        "Используй имена из задания, + * %, скобки только вокруг сумм под остатком, "
        "порядок слагаемых и множителей по тексту, без пробелов. До двух попыток.")


def response(task, log, args):
    if not log and args == ["card"]:
        return card(task)
    if 1 <= len(log) <= 2 and log[0]["args"] == ["card"] and len(args)==2 and args[0]=="submit":
        return DONE if args[1]==ANSWER[task] else "расхождение"
    return "недоступно"


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)<4 or sys.argv[2] not in tuple(TASKS):
        raise SystemExit("use folder, task, action")
    task = sys.argv[2]
    path = Path(sys.argv[1])/(task+".jsonl")
    log = read_log(path)
    if len(log)>=3 or any(r["text"]==DONE for r in log):
        raise SystemExit("finished")
    event(path, task, sys.argv[3:], lambda rows: response(task, rows, sys.argv[3:]))
