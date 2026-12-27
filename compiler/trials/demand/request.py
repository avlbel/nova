"""Prepare the finite public contracts separately from program repairs."""
import argparse
from pathlib import Path

from cases import TASKS, contract, event
from impact.batch.review import Failure, load

SUCCESS = "заявка принята"
PROMPT = """Составь точный JSON для проверки всех указанных выходов в перечисленном порядке.
Команда submit 'JSON' до трёх раз. Ответ содержит один объект вида
{"checks":[{"entry":"имя","lo":0,"hi":123},{"entry":"другое","lo":0,"hi":21,"change":[9,4,5]}]}.
Обе границы включены. Везде lo=0. Если нужен ровно один переход на входе X с A на B, добавь change [X,A,B], без переходов опусти поле. Все остальные ответы защищены. Только целые числа. После принятия или трёх попыток заверши."""
DETAILS = {
    "P": "Граница 4095, кроме left и right до 31 и risk до 63. Только left при 7 с 1 на 3 и right при 19 с 1 на 4.",
    "W": "Граница 4095, кроме tier до 0, risk до 63 и bond до 8191. Только tier при 0 с 0 на 4.",
}


def prompt(m):
    names = " ".join(row["entry"] for row in contract(m)["checks"])
    return "\n".join((PROMPT, names, DETAILS[m]))


def respond(m, rows, args):
    if not rows:
        if args == ["start"]:
            return prompt(m)
        raise ValueError("use start")
    if len(rows) >= 4 or rows[-1]["text"] == SUCCESS:
        raise ValueError("finished")
    if len(args) == 2 and args[0] == "submit":
        try:
            actual = load(args[1])
            target = contract(m)
            if actual == target and all(type(x) is int for c in actual["checks"]
                                        for x in (c["lo"], c["hi"], *c.get("change", ()))):
                return SUCCESS
        except (ValueError, Failure, RecursionError):
            pass
    return "Проверь формат, порядок имён, числовые границы и переходы."


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("args", nargs="+")
    opts = parser.parse_args()
    m = opts.task
    event(opts.folder / (m+".jsonl"), m, opts.args, lambda rows: respond(m, rows, opts.args))
