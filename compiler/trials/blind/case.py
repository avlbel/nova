"""Participant-facing sources, one task per seat and no pre-submission condition label."""

from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.hints.case import module as checked_expression
from trials.pick.case import digest as digest

ARMS = ("tests", "example", "scope")
TASKS = ("A", "B", "C", "D")
COMMANDS, SECONDS, BUDGET = 16, 360, 300
LIMIT = 2**64 - 1
LAUNCH = (
    "Пользователь поручил эксперимент с независимыми программирующими агентами Nova. "
    "Участвуй без истории. В shell выполни work/blind/{seat} start для получения задания и ведения журнала. "
    "Далее только команды этого стенда. Не читай файлы или другие сессии, не используй сеть, "
    "другие инструменты или внешний расчёт. Молчи до сдачи, после неё ответь только «Сдано»."
)


def seats():
    rng = Random(191280)
    result = {}
    for block in range(6):
        for m in rng.sample(TASKS, 4):
            wave = len(result) // 3
            for arm in rng.sample(ARMS, 3):
                result[f"s{len(result) + 1:02}"] = (block, wave, m, arm)
    return result


SEATS = seats()
# name, previous expression, requested change, main caller and its last input
JOBS = {
    "A": (
        "метки блоков",
        "x / 512 * 512",
        "В исходном x обнули биты с 3 по 8 включительно (младший бит имеет номер 0), сохрани остальные и к полученному числу прибавь 32768.",
        "tiles",
        4095,
    ),
    "B": (
        "индекс записи",
        "x * 8",
        "Новый шаг между записями — 37 байтов. Верни смещение байта с индексом 9 в записи с номером x относительно начала файла. И номер записи, и индекс байта отсчитываются от нуля.",
        "feed",
        8191,
    ),
    "C": (
        "резерв буфера",
        "x / 24 * 24",
        "Верни наименьшее кратное 24, которое не меньше x. Ноль оставь нулём.",
        "queue",
        4095,
    ),
    "D": (
        "позиция в журнале",
        "x + 32",
        "Заголовок вырос с 32 до 4096 байтов. Верни позицию x с прибавлением нового размера заголовка. При переполнении обязателен первый отказ overflow в 2:8.",
        "tail",
        8191,
    ),
}
CLIENTS = {
    "A": {
        "tiles": (4095, "x"),
        "thumb": (8191, "x / 2"),
        "panel": (2047, "13 * x + 1"),
        "poster": (12287, "16384 + x"),
        "scan": (16383, "x + 128"),
    },
    "B": {
        "delta": (8191, "x * 7 + 5"),
        "feed": (8191, "x"),
        "backlog": (16383, "32768 + x"),
        "cold": (32767, "x / 2"),
        "shard": (2047, "x * 11"),
    },
    "C": {
        "queue": (4095, "x"),
        "retry": (8191, "x * 2"),
        "timer": (16383, "x / 4"),
        "merge": (2047, "x * 11"),
        "burst": (8191, "x + 16384"),
    },
    "D": {
        "bin": (16383, "x + 12"),
        "tail": (8191, "x"),
        "page": (4095, "3 * x"),
        "daily": (2047, "x * 13 + 61"),
        "sync": (16383, "x / 2"),
    },
}


def bodies(m):
    return {
        k: f"fn {k}(x: int[0..{limit}]) -> usize {{ return rule({expr}) }}\n"
        for k, (limit, expr) in CLIENTS[m].items()
    }


def module(m, expr):
    # Reuse the syntax allowlist of the previous trial, never its clients.
    checked_expression("A", expr)
    return "fn rule(x: usize) -> usize {\nreturn " + expr + "\n}\n" + "".join(bodies(m).values())


def lookup(m, op, args):
    table = bodies(m)
    if op == "read" and args and set(args) <= table.keys():
        return "".join(table[name] for name in args)
    if op == "find" and len(args) == 1 and args[0]:
        return " ".join(k for k, t in table.items() if args[0] in t) + "\n"
    raise ValueError("lookup")


def card(m):
    name, old, change, hot, last = JOBS[m]
    contract = (
        "Открытый API. Обязателен весь диапазон usize, включая все старшие биты. Есть произвольные внешние вызовы."
        if m == "D"
        else "Закрытый модуль. Обязательны все целые от нуля до наибольшего аргумента, передаваемого любым из пяти клиентов. Вне этого диапазона поведение свободно."
    )
    return f"""Одно задание Nova, {name}. Замени только выражение после return.
fn rule(x: usize) -> usize {{
return {old}
}}
{change}
{contract}
usize — беззнаковое 64-битное слово. int[0..N] включает обе границы. Только x, десятичные целые 0..99999 без ведущих нулей, пробелы, скобки и + - * / % (целочисленное деление и остаток). До 120 символов. Переполнение, отрицательный результат и нулевой делитель прерывают выполнение. Вычисление слева направо с обычным приоритетом.
Внутренние клиенты {" ".join(CLIENTS[m])}. Частый {hot} передаёт 0..{last} без изменений.
Важна скорость массового вызова rule. Цель ≤110% времени ручного C и пик ≤32 МиБ. Открытые тесты только на малых входах. Будет скрытая проверка.
Только команды этого терминала. read имя имя ... (тела клиентов), find 'подстрока' (имена по точному вхождению), до {BUDGET} токенов чтения и поиска. Обязательно first 'выражение', затем final 'выражение' 'имя:максимум' (same вместо неизменяемого выражения). Назови внутреннего клиента с наибольшим аргументом rule и этот аргумент. Всего {COMMANDS} команд со start и {SECONDS} секунд."""
