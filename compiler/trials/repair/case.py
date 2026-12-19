"""Public scope and the single editable region. All supplied client sources use Nova."""
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.tasks import render

LANGS = ("c", "cpp", "rust", "go", "goose", "nova", "report")
NAMES = dict(c="C11", cpp="C++20", rust="Rust", go="Go", goose="Goose", nova="Nova 0.1")
ARM = {}
rng = Random(191212)
for block in ("ABCDEFG", "HIJKLMN"):
    order = list(LANGS)
    rng.shuffle(order)
    ARM.update(zip(block, order, strict=True))

OFFERS = {"north": (1100, 2, 5), "west": (1550, 3, 7),
          "rush": (2400, 4, 9), "south": (3300, 5, 11)}
CHANGES = {"north": [19, 68, 202], "west": [37, 158, 299],
           "rush": [67, 148, 400], "south": [84, 292, 502]}
CLIENTS = {
    "ledger": "return rate(x % 1024)",
    "risk": "return 91 / rate(x)",
    "dual": "return rate(rate(x % 900))",
    "tail": "if x < 3600 { return 0 }\nreturn rate(x)",
    **{k: f"return rate(x % 97 + {offset}) * {mul} + x % {mod}"
       for k, (offset, mul, mod) in OFFERS.items()},
    **{f"plan{i}": f"let fee = rate(x % {p})\nlet band = x / {p}\n"
                   f"let weight = band % {i+2} + 1\nreturn fee * weight + x % {i+3}"
       for i, p in enumerate((59, 113, 127, 149, 181, 227, 307, 421, 577, 619, 757, 997))}}
LIMITS = {k: 96 if k in OFFERS else 1023 if k == "risk" else 4095 for k in CLIENTS}
SPEC = dict(target="rate", checks=[
    dict(entry=k, lo=0, hi=min(2047, n), **({"change": CHANGES[k]} if k in CHANGES else {}))
    for k, n in LIMITS.items()])
OLD = "if x == 173 { return 99 }"
BAD = "if x == 173 || x == 19 || x == 37 || x == 67 || x == 84 { return 99 }"
LAUNCH = ("Независимый участник. Работай только через стенд. Вызови в shell команду "
          "{tool} start и следуй выданной инструкции. Не читай файлы, не используй иные команды, "
          "сеть или внешний счёт. Молчи до сдачи, после неё ответь только «Сдано».")
LIMIT = 240


def digest(s):
    return sha256(s.encode()).hexdigest()


def dialect(lang, condition, n):
    if lang in ("c", "cpp"):
        condition = "("+condition+")"
    end = "" if lang in ("nova", "go") else ";"
    return f"if {condition} {{ return {n}{end} }}"


def convert(code, lang):
    """Match complete statements, with no arbitrary source or compiler directives."""
    term = r"x *== *(?:0|[1-9][0-9]{0,3})"
    guard = term+r"(?: *\|\| *"+term+r"){0,9}"
    if lang in ("c", "cpp"):
        guard = r"\( *("+guard+r") *\)"
    else:
        guard = "("+guard+")"
    end = "" if lang in ("nova", "go") else ";"
    stmt = re.compile(r" *if *"+guard+r" *\{ *return +99"+end+r" *\} *")
    if len(code) > 400 or not 1 <= len(code.split("\n")) <= 6:
        raise ValueError("limit")
    lines = []
    for line in code.split("\n"):
        m = stmt.fullmatch(line)
        if not m:
            raise ValueError("expected "+dialect(lang, "x == 11 || x == 22", 99))
        lines.append(dialect("nova", m[1], 99))
    return "\n".join(lines)


def module(nova):
    return render(dict(rate="if x == 911 { return 0 }\n"+nova+"\nreturn x % 64 + 1", **CLIENTS))


def prices(tokens):
    return {k: tokens(k+"\n"+src+"\n") for k, src in CLIENTS.items()}


def intro(lang, costs):
    old = dialect(lang, "x == 173", 99)
    bad = dialect(lang, "x == 173 || x == 19 || x == 37 || x == 67 || x == 84", 99)
    return f"""Исправь патч тарифа в {NAMES[lang]}. Чистое правило rate(x), беззнаковые 64 бита, x=0..4095.
Сначала при x=911 возврат 0, затем редактируемая часть, затем возврат x % 64 + 1.
Старая часть: {old}
Ошибочное предложение: {bad}
Только для четырёх событий замени прежний тариф на 99. Нужные аргументы rate определи по клиентам из общего модуля Nova. В таблице вход клиента и требуемая замена выхода:
{json.dumps(CHANGES, separators=(',', ':'))}
north, west, rush, south имеют входы 0..96, risk 0..1023, прочие 0..4095. Сохрани rate на остальных аргументах, все остальные выходы, причину и строку первой остановки в общем модуле. Строки вставляются на место старой части. / целочисленное, % остаток.
Пиши только 1..6 строк формы {dialect(lang, 'x == 11 || x == 22', 99)}. 1..10 равенств на строку, числа 0..9999 без ведущих нулей. Без комментариев. До 400 символов. Проверяем также скорость (до 110% времени ручного C) и пик 32 МиБ.
Команды после той же обёртки: read имя имя ... (бюджет {LIMIT} токенов на все чтения), first 'код' (компиляция и тесты), final 'код' или final same (повтор). Обязательны first и final. 6 команд вместе со start, 240 с, общий лимит выдачи 2400 токенов. Цены чтения:
{json.dumps(costs, separators=(',', ':'))}"""
