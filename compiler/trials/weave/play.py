"""Logged participant terminal. No grading code."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, brief, compile_one, inspect, observe
from impact.audit.verify import Failure
from nova01 import Error
from trials.repair.play import token_counter
from trials.pick.fold import expand, fold
from trials.weave.case import (
    SEATS,
    COMMANDS,
    SECONDS,
    LIMIT,
    DATA,
    KEYS,
    SPECIAL,
    contract,
    digest,
    module,
    draft,
    lookup,
)


def public(m, form, expr):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            cost = Cost()
            compile_one(exe, module(m, form, expr), ["tier"], cost)
            for x in (0, 1, 100, 4095):
                (actual,) = observe(exe, 0, range(x, x + 1), cost)
                if actual != DATA[m][1] // 128:
                    return f"ошибка tier({x})"
            return "ok"
    except (Error, sp.CalledProcessError, Failure, ValueError):
        return "ошибка формата или сборки"


def summary(m, form):
    pair = [module(m, form, v).encode() for v in (DATA[m][0], draft(m))]
    _, result = inspect(pair, contract(m), run=True, chains=True, reuse=True)
    raw = brief(result)
    short = fold(raw)
    assert expand(short) == raw
    return short + "\n"


QUIZ = """ Четвёртым словом команды final передай один аргумент 'foo:100|bar:200' в том же порядке модулей. Для каждого укажи имя неизвестного клиента в отчёте о черновике и первый непроверенный вход расширенного клиента. Оценивается отдельно."""


def packet(order, method, tokens):
    form, arm = method.split("_")
    text = f"""Напиши две формулы Nova, модули в порядке {order}. В каждом правится только выражение после return в rule(x: usize) -> usize, x=0..4095. Для КАЖДОГО x выдать наименьший целый код в новом интервале, при котором все 24 клиента сохраняют прежние результаты. Цепочка клиент → relay(x) → rule(x), relay просто возвращает rule(x). Клиенты принимают x=0..4095, один расширен до 8191. У 21 из них ответ зависит от кода только через чётность, её обязательно сохранить. Остальные трое накладывают дополнительные ограничения. Их можно вывести из тел. Также сохранить risk(x)=9/(x%64)+rule(x)%2 на 0..63, включая место остановки. tier(x)=rule(x)/128 должен соответствовать новому интервалу. Открытые проверки только tier при 0,1,100,4095. Скрытые проверяют полную область и минимальность. Цели ≤110% C и ≤32 МиБ.
Сдавай выражение без return, до 120 символов. Только x, целые 0..9999 без ведущих нулей, пробелы, скобки и + - * / % (целочисленное деление и остаток, беззнаковая арифметика, переполнение и деление на ноль останавливают программу). Черновики могут быть ошибочны.
Бюджет на модуль {LIMIT} токенов на отчёт (если выдан), поиск и чтение. Команды тем же путём: read A имя имя ... (выдаёт тела), find A 'подстрока' (имена из списка 24 по точному вхождению в тело), аналогично B. До {COMMANDS} команд со start и {SECONDS} секунд. Только этот терминал, без внешнего расчёта.
Сначала first 'выражение {order[0]}' 'выражение {order[1]}'. Затем final 'выражение {order[0]}' 'выражение {order[1]}' (same вместо неизменяемого выражения)."""
    if arm == "fold":
        text += QUIZ
    charges = {}
    for m in order:
        report = summary(m, form) if arm == "fold" else ""
        charges[m] = tokens(report)
        old, start = DATA[m]
        text += f"""
{m} старое {old} нужно {start}..{start + 127}
черновик {draft(m)} тесты {public(m, form, draft(m))}
клиенты {" ".join(KEYS[m])}
расширен {SPECIAL[m][1]}
{report}осталось {LIMIT - charges[m]}"""
    return text, charges


def submitted(order, log, stage):
    first = next((e["args"][1:3] for e in log if e["status"] == "first"), None)
    if first is None:
        return {}
    if stage == "first":
        return dict(zip(order, first, strict=True))
    final = next((e["args"][1:3] for e in log if e["status"] == "final"), None)
    if final is None:
        return {}
    return {m: (v if w == "same" else w) for m, v, w in zip(order, first, final, strict=True)}


def answer(seat, log, args, tokens):
    _, order, method = SEATS[seat]
    form, arm = method.split("_")
    if not log and args == ["start"]:
        text, charges = packet(order, method, tokens)
        return "start", text, charges
    if not log or log[-1]["status"] == "final":
        raise ValueError("not open")
    op, *fields = args
    first = submitted(order, log, "first")
    if op in ("read", "find") and len(fields) > 1 and fields[0] in DATA:
        m, *keys = fields
        left = LIMIT - sum(e["charges"].get(m, 0) for e in log)
        try:
            text = lookup(m, form, op, keys)
        except ValueError:
            return "denied", "Проверь имена.", {}
        n = tokens(text)
        if n > left:
            return "denied", f"Не хватит. Осталось {left}.", {}
        return op, text + f"{m} осталось {left - n}", {m: n}
    if op == "first" and len(fields) == 2 and not first:
        pairs = dict(zip(order, fields, strict=True))
    elif op == "final" and first and len(fields) == 2 + int(arm == "fold"):
        pairs = submitted(order, log + [dict(status="final", args=args)], "final")
    else:
        return "denied", "Проверь команду, порядок и число аргументов.", {}
    return op, "\n".join(m + " " + public(m, form, v) for m, v in pairs.items()), {}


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
