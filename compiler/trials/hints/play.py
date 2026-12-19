"""Log all terminal exchanges. No hidden performance or correctness results."""

from functools import lru_cache
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, Failure, compile_one, observe
from impact.why.explain import explain, brief
from nova01 import Error
from trials.hints.case import (
    DATA,
    CLIENTS,
    SEATS,
    COMMANDS,
    SECONDS,
    LIMIT,
    digest,
    module,
    lookup,
    old,
)
from trials.repair.play import token_counter

INTRO = f"""Два задания Nova по очереди. Меняешь только выражение после return в fn rule(x: usize) -> usize. Для каждого целого x от 0 до максимума, передаваемого любым из пяти клиентов, вернуть прежний результат плюс указанное смещение. Других вызовов нет. За пределами этой области поведение свободно. Главный клиент обслуживает частые обращения. Остальные тоже обязательны. В int[0..N] границы включены. Важны правильность и скорость массового вызова rule на допустимых входах. Цель ≤110% времени ручного C с битовой маской и пик ≤32 МиБ. Открытые пробы только на четырёх входах главного клиента. Скрытые проверяют всю область.
Выражение до 120 символов, только x, десятичные целые 0..99999 без ведущих нулей, пробелы, скобки и + - * / % (целочисленное деление и остаток). Переполнение и деление на ноль прерывают выполнение.
Только команды этого терминала, без внешнего расчёта. Тем же путём read имя имя ... (полные функции), find 'подстрока' (имена по точному вхождению). На задачу {LIMIT} токенов выдачи поиска и чтения. Всего {COMMANDS} команд со start и {SECONDS} секунд.
Сначала first 'выражение', затем final 'выражение' 'имя:максимум' (same вместо неизменяемого выражения). Назови клиента с наибольшим аргументом rule и этот аргумент. После final выдаётся следующее задание."""
EXTRA = {
    "tests": "",
    "ask": " После first можно один раз вызвать why для объяснения проверок в C на 64 битах.",
    "auto": " После first увидишь объяснение проверок в C на 64 битах.",
}


def card(m, arm, first):
    title, d, shift, hot, limit = DATA[m]
    return (
        ((INTRO + EXTRA[arm] + "\n") if first else "")
        + f"""{m} {title}
старое {old(m)}
смещение {shift}
клиенты {" ".join(CLIENTS[m])}
главный {hot} передаёт 0..{limit} без изменений"""
    )


@lru_cache(maxsize=None)
def public(m, code):
    _, d, offset, _, limit = DATA[m]
    try:
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "test"
            cost = Cost()
            compile_one(exe, module(m, code), ["rule"], cost)
            for x in (0, d - 1, d, limit):
                if observe(exe, 0, range(x, x + 1), cost)[0] != offset + x // d * d:
                    return f"ошибка rule({x})"
            return "ok"
    except (Error, ValueError, sp.CalledProcessError, Failure):
        return "ошибка формата или сборки"


@lru_cache(maxsize=None)
def hint(m, code):
    try:
        return brief(explain(module(m, code), "rule", bits=64, hi=DATA[m][-1]))
    except (Error, ValueError):
        return "Объяснение недоступно."


def current(s, log):
    return SEATS[s][1][sum(e["status"] == "final" for e in log) :][:1]


def submitted(m, log, stage):
    found = {
        e["status"]: e["args"][1]
        for e in log
        if e["module"] == m and e["status"] in ("first", "final")
    }
    code = found.get(stage)
    if stage == "final" and code == "same":
        return found["first"]
    return code


def answer(s, log, args, tokens):
    _, order, arm = SEATS[s]
    m = current(s, log)
    if not log and args == ["start"]:
        return "start", card(m, arm, True), 0, 0
    if not log or not m:
        raise ValueError("closed")
    entries = [r for r in log if r["module"] == m]
    first = submitted(m, entries, "first")
    op, *fields = args or [""]
    if op in ("read", "find"):
        left = LIMIT - sum(r["charge"] for r in entries)
        try:
            text = lookup(m, op, fields)
        except ValueError:
            return "denied", "Проверь имена.", 0, 0
        n = tokens(text)
        if n > left:
            return "denied", f"Не хватит. Осталось {left}.", 0, 0
        return op, text + f"осталось {left - n}", n, 0
    if op == "first" and len(fields) == 1 and first is None:
        text = public(m, fields[0])
        extra = "\n" + hint(m, fields[0]) if arm == "auto" else ""
        return op, text + extra, 0, tokens(extra)
    if (
        op == "why"
        and not fields
        and first is not None
        and arm == "ask"
        and not any(e["status"] == "why" for e in entries)
    ):
        text = hint(m, first)
        return op, text, 0, tokens(text)
    if op == "final" and first is not None and len(fields) == 2:
        text = public(m, first if fields[0] == "same" else fields[0])
        return (
            op,
            text + "\n" + (card(order[1], arm, False) if m == order[0] else "Серия завершена."),
            0,
            0,
        )
    return "denied", "Проверь команду, порядок и число аргументов.", 0, 0


def main():
    seat, path, *args = sys.argv[1:]
    path = Path(path)
    log = json.loads(path.read_text()) if path.exists() else []
    tokens = token_counter()
    start = time_ns()
    if log and (start - log[0]["end"] > SECONDS * 10**9 or len(log) >= COMMANDS):
        raise SystemExit("Лимит времени или команд")
    status, text, charge, feedback = answer(seat, log, args, tokens)
    log.append(
        dict(
            start=start,
            end=time_ns(),
            module=current(seat, log),
            args=args,
            status=status,
            charge=charge,
            feedback=feedback,
            tokens=tokens(text + "\n"),
            sha256=digest(text + "\n"),
        )
    )
    path.write_text(json.dumps(log, ensure_ascii=False))
    print(text)


if __name__ == "__main__":
    main()
