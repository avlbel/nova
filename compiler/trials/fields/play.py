"""Participant terminal. Immutable tasks, no hidden grader, fresh observations per revision."""

from functools import lru_cache
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, Failure, brief, compile_one, observe
from impact.terms.registry import Version, packet, resolve, Session, dump
from nova01 import Error
from trials.fields.case import (
    COMMANDS,
    SECONDS,
    LIMIT,
    SEATS,
    KEYS,
    SLICES,
    contract,
    digest,
    draft,
    lookup,
    module,
    page,
    upstream,
)
from trials.pick.fold import expand, fold
from trials.repair.play import token_counter

INTRO = f"""Три последовательные миграции кодов. Сдавай только выражение после return в fn rule(x: usize) -> usize, x=0..4095. Для КАЖДОГО x выдать наименьшее число в указанном новом интервале, сохранив результаты всех 24 клиентов на их полных областях. relay(x) возвращает rule(x) без изменений, иногда через bridge. Клиенты принимают 0..4095, один указанный до 8191. У 21 из них ответ зависит от кода только через чётность, её обязательно сохранить. Остальные трое накладывают дополнительные ограничения, их можно вывести из тел. Также сохранить risk(x)=7/(x%32)+rule(x)%2 на 0..31, включая остановку. Открытые проверки только номера страницы rule(x)/4096 при 0,1,100,4095. Черновики могут быть ошибочны. Скрытые проверки полные. Цели ≤110% C и ≤32 МиБ.
Синтаксис Nova, до 180 символов, только x, целые 0..99999 без ведущих нулей, пробелы, скобки и + - * / % (целочисленные деление и остаток, беззнаковая арифметика, переполнение и деление на ноль останавливают программу).
Тем же путём read имя имя ... (тела), find 'подстрока' (имена из 24 с точным вхождением в тело). Сначала first 'выражение', затем final 'выражение' (same вместо неизменяемого выражения). После final открывается следующая версия с общей для всех базой. Клиенты меняются! До {COMMANDS} команд со start и {SECONDS} секунд. Только этот терминал, без внешнего расчёта. На версию {LIMIT} токенов на отчёт (если выдан), поиск и чтение."""
QUIZ = """ Пакет требований full содержит проверки черновика, use повторяет их с возможной заменой строки row от нуля. К каждой final добавь один аргумент 'имя:число'. Укажи клиента с неизвестным результатом в отчёте и первый НЕ проверенный отчётом вход расширенного клиента (all вместо числа при полном охвате). Это оценивается отдельно."""


@lru_cache(maxsize=None)
def public(m, expr):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            cost = Cost()
            compile_one(exe, module(m, expr), ["page"], cost)
            for x in (0, 1, 100, 4095):
                if observe(exe, 0, range(x, x + 1), cost)[0] != page(m) // 4096:
                    return f"ошибка page({x})"
            return "ok"
    except (Error, ValueError, sp.CalledProcessError, Failure):
        return "ошибка формата или сборки"


def delivery(m, arm):
    if arm == "tests":
        return None, None, ""
    # A new command has a fresh process. Recover only the last accepted conditions.
    prev = None
    for i in range(1, int(m[1])):
        current = Version(dump(contract(m[0] + str(i))))
        prev = resolve(current, packet(current, prev if arm == "link" else None), prev)
    v = Version(dump(contract(m)))
    return prev, v, packet(v, prev if arm == "link" else None)


@lru_cache(maxsize=None)
def evidence(m, arm):
    if arm == "tests":
        return "", ""
    prev, v, msg = delivery(m, arm)
    review = Session(memo=False)
    review.previous = prev
    raw = tuple(module(m, e).encode() for e in (upstream(m), draft(m)))
    _, result = review.check(raw, v, msg)
    assert "checks" in result
    text = brief(result)
    short = fold(text)
    assert expand(short) == text
    return msg + "\n", short + "\n"


def card(m, arm, tokens):
    head = (INTRO + ("" if arm == "tests" else QUIZ) + "\n") if m[1] == "1" else ""
    wire, short = evidence(m, arm)
    charge = tokens(short)
    left = LIMIT - charge
    text = (
        head
        + f"""{m} старое {upstream(m)}
нужно {page(m)}..{page(m) + 4095}
клиенты {" ".join(KEYS[m[0]])}
расширен {SLICES[m][2][0]}
черновик {draft(m)} тесты {public(m, draft(m))}
{wire}{short}осталось {left}"""
    )
    return text, charge


def current(seat, log):
    return SEATS[seat][1] + str(1 + sum(e["status"] == "final" for e in log))


def submitted(m, log, stage):
    found = {}
    for e in log:
        if e["module"] == m and e["status"] in ("first", "final"):
            found[e["status"]] = e["args"][1]
    result = found.get(stage)
    if stage == "final" and result == "same":
        return found["first"]
    return result


def answer(seat, log, args, tokens):
    _, series, arm = SEATS[seat]
    m = current(seat, log)
    if not log and args == ["start"]:
        text, n = card(m, arm, tokens)
        return "start", text, {m: n}
    if not log or m[1] == "4":
        raise ValueError("not open")
    op, *fields = args or [""]
    first = submitted(m, log, "first")
    if op in ("read", "find"):
        left = LIMIT - sum(e["charges"].get(m, 0) for e in log)
        try:
            text = lookup(m, op, fields)
        except ValueError:
            return "denied", "Проверь имена.", {}
        n = tokens(text)
        if n > left:
            return "denied", f"Не хватит. Осталось {left}.", {}
        return op, text + f"осталось {left - n}", {m: n}
    if op == "first" and len(fields) == 1 and first is None:
        return op, public(m, fields[0]), {}
    if op == "final" and first is not None and len(fields) == 1 + int(arm != "tests"):
        response = public(m, first if fields[0] == "same" else fields[0])
        if m[1] == "3":
            return op, response + "\nСерия завершена.", {}
        following = series + str(int(m[1]) + 1)
        text, n = card(following, arm, tokens)
        return op, response + "\n" + text, {following: n}
    return "denied", "Проверь команду, порядок и число аргументов.", {}


def main():
    seat, path, *args = sys.argv[1:]
    path = Path(path)
    log = json.loads(path.read_text()) if path.exists() else []
    tokens = token_counter()
    start = time_ns()
    if log and (start - log[0]["end"] > SECONDS * 10**9 or len(log) >= COMMANDS):
        raise SystemExit("Лимит времени или команд")
    status, text, charges = answer(seat, log, args, tokens)
    log.append(
        dict(
            start=start,
            end=time_ns(),
            module=current(seat, log),
            args=args,
            status=status,
            charges=charges,
            tokens=tokens(text + "\n"),
            sha256=digest(text + "\n"),
        )
    )
    path.write_text(json.dumps(log, ensure_ascii=False))
    print(text)


if __name__ == "__main__":
    main()
