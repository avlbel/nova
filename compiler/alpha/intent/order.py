"""One source and one diagnostic. Vary only the required output and the advice."""
import random
from pathlib import Path
import sys
import task

COMMAND = "python3 -BS work/alpha35/order.py"
PROMPT = task.PROMPT.replace(task.COMMAND, COMMAND)
GOALS = {"D": "Сначала B, затем LF.", "T": "Сначала LF, затем B."}
ARMS = ("body", "hint")
ORIGINAL = task.transition


def seats():
    blocks = [(t, r, m) for t in GOALS for r in range(1, 7) for m in ARMS]
    random.Random(31201).shuffle(blocks)
    return {f"{i:02}": row for i, row in enumerate(blocks, 1)}


def command(seat, op, edit=""):
    return task.command(seat, op, edit).replace(task.COMMAND, COMMAND, 1)


def card(seat):
    t, _, _ = seats()[seat]
    return ("Исправь программу Nova. На выходе ровно два байта. "
            "B — последний входной байт либо 65 на пустом входе. LF равен 10. "
            + GOALS[t] + "\nМенять разрешено только последний аргумент вызова put в route. "
            "Напиши явный повторный заём в виде &mut имя с одним пробелом. "
            "Сохрани все остальные байты. Если есть checked=true, предложенная копия "
            "прошла проверку профиля компилятора. Индексы байтов от нуля.\n"
            'Редактор заменяет все точные совпадения ["старый текст","новый текст"] '
            'или вставляет текст одновременно перед указанными байтами [[позиции],"текст"]. '
            "До трёх правок, каждая сразу проверяется. После допуска заверши. "
            "Других команд нет. Передай JSON так\n" + command(seat, "put", "JSON\n") + "\n")


def move(seat, previous, src, op, edit, root):
    _, _, mode = seats()[seat]
    if op == "start":
        assert not previous and not edit
        err = task.inspect(src, mode, root)
        assert err
        return src, card(seat) + src.decode() + err, False
    assert op == "put" and previous
    # The frozen A11 editor has no access to the oracle.
    return ORIGINAL(seat, previous, src, op, edit, root)


task.seats = seats
if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[1] not in seats():
        raise SystemExit("use assigned seat")
    task.transition = move
    task.main()
