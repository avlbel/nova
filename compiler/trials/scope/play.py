"""Participant terminal. Only bounded source reads and visible tests. No hidden oracle."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, brief, compile_one, inspect, observe
from nova01 import Error
from trials.repair.play import token_counter
from trials.pick.fold import expand, fold
from trials.scope.case import (
    SEATS,
    COMMANDS,
    SECONDS,
    LIMIT,
    DATA,
    NAMES,
    SPECIAL,
    body,
    branches,
    compact,
    contract,
    digest,
    module,
    names,
    parse,
    targets,
)


def public(m, code):
    try:
        parse(m, code)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            cost = Cost()
            compile_one(exe, module(m, code), ["left", "right"], cost)
            wrong = []
            for i, (name, (x, _, new)) in enumerate(targets(m).items()):
                (actual,) = observe(exe, i, range(x, x + 1), cost)
                if actual != new:
                    wrong.append(f"{name}({x})={actual}, нужно {new}")
            return " ".join(wrong) if wrong else "ok"
    except (Error, sp.CalledProcessError):
        return "ошибка компиляции"
    except ValueError:
        return "ошибка формата"


def summary(m, arm):
    if arm == "tests":
        return ""
    pair = [module(m, branches(m, v)).encode() for v in (False, True)]
    _, result = inspect(pair, contract(m), run=True, chains=True, reuse=True)
    raw = brief(result)
    short = fold(raw)
    assert expand(short) == raw
    return (raw if arm == "full" else short) + "\n"


def packet(order, arm, tokens):
    intro = f"""Три независимых правки Nova. Порядок {order}. Каждый модуль отдельно. Отредактируй блок исключений rule(x: usize) -> usize, x=0..4095. Перед блоком if x == 0 {{ return 0 }}, после return x % 97 + 1. В блоке 1..4 строки вида if x == 123 {{ return 45 }} через | в одном аргументе (≤250 символов). Только два указанных ключа и числа 1..96 без ведущих нулей. Деление целочисленное, % остаток.
Изменить ровно два результата, left(7) и right(19), вызовы rule с первым и вторым ключами соответственно, результат /16. Допустим любой код нужного класса при сохранении ВСЕХ прочих выходов, в том числе причины и позиции остановки. Области left и right 0..31, risk 0..63, остальные 0..2047 кроме указанного расширенного 0..4095. Обязательные переходы в заявке даны как [вход,старое,новое]. Черновик проходит открытые тесты двух переходов, но может нарушать совместимость. Скрытая оценка перебирает все выходы, включая отказ анализа и расширение. Цели ≤110% времени C и ≤32 МиБ.
В каждой группе из 24 клиентов ровно 20 учитывают код только через его чётность. Каждый из них чувствителен к её изменению. У четырёх особых клиентов свои формулы. Гарантия относится только к этим задачам.
Бюджет на модуль {LIMIT} токенов включает сводку черновика (если есть), тела и поиск. Вызови тем же путём read P имя имя ... или find P 'подстрока' для списка имён с точным вхождением в тело. Аналогично T и D. Одно тело с именем до 55 токенов. Никаких иных инструментов. {COMMANDS} команд со start, {SECONDS} секунд.
Сначала first 'блок {order[0]}' 'блок {order[1]}' 'блок {order[2]}'. Обратная связь по сдачам только два открытых теста на модуль. Затем final с тремя аргументами в том же порядке (same вместо неизменяемого блока разрешён)"""
    if arm == "tests":
        intro += ". Сводок нет."
    else:
        intro += """ и четвёртым аргументом ИТОГО три группы через | в тех же кавычках вида 'отказ:граница:нарушение,нарушение|...|...'. Про сводку исходного ЧЕРНОВИКА в каждом модуле укажи имя неизвестного выхода, первый непроверенный вход расширенного выхода, имена выходов с подтверждённым нарушением через запятую. Не перечисляй безопасные. Пример группы foo:100:bar,baz. Оценка этого ответа отдельная."""
    charges = {}
    for m in order:
        text = summary(m, arm)
        charges[m] = tokens(text)
        assert charges[m] <= LIMIT
        intro += f"""
{m} {compact(targets(m))}
старый {branches(m)}
черновик {branches(m, True)}
открытые тесты черновика {public(m, branches(m, True))}
клиенты {NAMES[m]}
расширен {SPECIAL[m][2]} до 4095
{text}осталось {LIMIT - charges[m]}"""
    return intro, charges


def submitted(order, log, stage):
    first = next((e["args"][1:4] for e in log if e["status"] == "first"), None)
    if first is None:
        return {}
    final = next((e["args"][1:4] for e in log if e["status"] == "final"), None)
    if stage == "first":
        return dict(zip(order, first, strict=True))
    if final is None:
        return {}
    return {m: (v if w == "same" else w) for m, v, w in zip(order, first, final, strict=True)}


def lookup(m, op, keys):
    if op == "read" and keys and set(keys) <= names(m).keys():
        return "".join(body(m, k) for k in keys)
    if op == "find" and len(keys) == 1 and keys[0]:
        return " ".join(k for k, v in names(m).items() if keys[0] in v) + "\n"
    raise ValueError("lookup")


def answer(seat, log, args, tokens):
    _, order, arm = SEATS[seat]
    if not log and args == ["start"]:
        text, charges = packet(order, arm, tokens)
        return "start", text, charges
    if not log or log[-1]["status"] == "final":
        raise ValueError("not open")
    op, *fields = args
    first = submitted(order, log, "first")
    if op in ("read", "find") and len(fields) > 1 and fields[0] in DATA:
        m, *keys = fields
        left = LIMIT - sum(e["charges"].get(m, 0) for e in log)
        try:
            text = lookup(m, op, keys)
        except ValueError:
            return "denied", "Проверь имена.", {}
        n = tokens(text)
        if n > left:
            return "denied", f"Не хватит. Осталось {left}.", {}
        return op, text + f"{m} осталось {left - n}", {m: n}
    if op == "first" and len(fields) == 3 and not first:
        pairs = dict(zip(order, fields, strict=True))
    elif op == "final" and first and len(fields) == 3 + int(arm != "tests"):
        pairs = submitted(order, log + [dict(status="final", args=args)], "final")
    else:
        return "denied", "Проверь команду, порядок и число аргументов.", {}
    return op, "\n".join(m + " " + public(m, v) for m, v in pairs.items()), {}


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
