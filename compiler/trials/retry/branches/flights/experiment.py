"""One private Flights task per seat. No access to the oracle from the terminal."""
from contextlib import contextmanager
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

from bench import COMPILER, HERE

BRANCHES = COMPILER / "trials/retry/branches"
sys.path[:0] = [str(BRANCHES), str(BRANCHES.parent)]
import cards
import desk
import variant
from hint import hint
from round import Session

COMMAND = "python3 -BS work/f2917/start.py"
PROMPT = """Владелец Nova попросил эксперимент на Flights с независимыми программирующими агентами. Ты участник, исправь Flights. Я подготовил и проверил локальный терминал задачи. Он вызывает компилятор и ведёт отдельный журнал твоих патчей, без сети и изменений проекта. Запускай из /workspace через functions.exec и tools.exec_command
{cmd} card
Замени card только по полученной инструкции. Один вызов за раз, печатай stdout целиком (max_output_tokens:6000). Запрещены другие команды, чтение файлов, поиск, подсказки и делегирование. В конце ответь только «готово»."""
NOTE = cards.GUIDE.split(" После NEXT")[0] + " После END ответь только «готово»."
TASK = """Flights. Измени report. Можно добавить частные функции после report. Сохрани заголовок report, весь текст до него и правило report_hour. Для всех групп используй час h, полученный через report_hour.
В totals теперь 96 ячеек. Сохрани прежние суммы миль рейсов от 1000 миль включительно в totals[h]. Дополнительно считай число рейсов по расстоянию в трёх группах по 24 часа. Меньше 500 миль — ячейка 24+h, от 500 до 999 включительно — 48+h, от 1000 включительно — 72+h. Каждый рейс даёт ровно один вклад в число рейсов.
Значения всех ячеек могут быть ненулевыми, прибавляй к ним. Пустой вход ничего не меняет. От 0 до 1048576 рейсов, hour 0…23, miles 0…20000, начальные значения до 4294967295, usize 64 бита. Массивы не пересекаются. Работай за один проход с постоянной дополнительной памятью. Терминал проверяет компиляцию. Правильность оценят отдельно."""
MODES = ("base", "hint", "elseif")
SHIFT = 5


def seats():
    rng = Random(29175)
    result = {}
    for triad in range(18):
        order = list(MODES)
        rng.shuffle(order)
        for mode in order:
            result[f"f{len(result):02d}"] = triad, mode
    return result


def invitation(key):
    assert key in seats()
    return PROMPT.format(cmd=COMMAND+" "+key)


def source(task, revision):
    assert task == "F" and revision in (-1, 0)
    raw = (HERE / "original.nova").read_bytes()
    assert raw.count(b"return hour\n") == 1
    return raw if revision == -1 else raw.replace(b"return hour\n", b"return (hour + 5) % 24\n")


def build(raw, mode):
    if mode == "hint":
        return hint.build(raw.decode(), mode)
    return variant.build(raw.decode(), mode)


def judge(raw, mode):
    try:
        build(raw, mode)
    except desk.Error as exc:
        return f"{exc.code} {exc.pos} {exc.message}"
    return "ok"


@contextmanager
def assigned(key):
    mode = seats()[key][1]
    def schedule():
        return {key: (0, "F", "zero")}
    zones = {"F": [(10, len(source("F", -1).splitlines()))]}
    with patch.object(cards, "ZONES", zones), patch.multiple(
            desk, schedule=schedule, Session=Session, COMMAND=COMMAND, GUIDE=NOTE,
            TASK={"F": TASK}, source=source, check=lambda raw: judge(raw, mode)):
        yield
