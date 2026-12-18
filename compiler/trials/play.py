"""Operator for one anonymous trial. Each seat has a separate append-only transcript."""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from trials.engine import feedback, MAX
from trials.tasks import TASKS, render

CELLS = {"A": ("self", True), "B": ("plain", True), "C": ("self", False),
         "D": ("fixed", False), "E": ("plain", False), "F": ("fixed", True)}
FIXED = json.loads((HERE / "fixed.json").read_text())
INSTRUCTIONS = """Внеси изменения в четыре независимых модуля Nova. Заданы наблюдаемые выходы,
тесты и начальные фрагменты. Все функции имеют единственный аргумент x: usize и
результат usize. Вход — любое целое от 0 до 18446744073709551615. Арифметика
беззнаковая с остановкой при переполнении или делении на ноль. / целочисленное.
Nova допускает let t = выражение, if t < 2 { return 1 }, return t, вызовы f(x),
операции + - * / % == != > >= < <= && ||. По одной инструкции на строку, без ;
Можно менять тела любых перечисленных функций даже без запроса их исходника.
Сохраняй сигнатуры, не добавляй функций, циклов, рекурсии, массивов, записей или
внешних зависимостей. Нужны общие решения без распознавания примеров.

Команды стенда после start:
read ИМЯ — дополнительные определения одного модуля. Всего не более двух модулей
за сессию, до первой подачи или после неё. Ограничение имитирует малый контекст.
first — отправь в stdin один JSON со всеми первыми правками, форма
{"sensor":{"live":"return ..."},"boxes":{...},"clock":{...},"tag":{...}}.
Только тела без сигнатур. Переводы строк внутри JSON-строк экранируй через \\n.
fail показывает функцию, вход, ожидание и полученное значение. [] означает успех
только на доступных проверках. По каждому модулю допускается одна коррекция.
final — JSON {"patch":{},"accept":["sensor","boxes","clock","tag"]}.
patch содержит ТОЛЬКО исправления поверх first, тем же форматом, пропущенные
тела сохраняются. В accept укажи только модули, которые считаешь готовыми.
После final больше ничего не меняй. Не более 6000 байт правок на каждую подачу.
На всё 240 секунд от получения start, до 6 команд вместе со start."""
SELF = """До first обязательно вызови contract с собственными проверками в stdin.
JSON по всем четырём модулям, от 1 до 3 троек на модуль, например
{"sensor":[["live",40,2]],...}. Задай полезные проверки сохранения поведения
и изменений. После фиксации их нельзя менять. Они исполняются вместе с тестами."""


def packet(mode):
    rows = [INSTRUCTIONS]
    for key, (brief, visible, other, tests) in TASKS.items():
        rows.extend([key, brief, render(visible), "Дополнительные функции: "+", ".join(other),
                     "Тесты [функция,x,ответ]: "+json.dumps(tests)])
    if mode == "fixed":
        rows += ["Дополнительный неизменяемый контракт:", json.dumps(FIXED)]
    if mode == "self":
        rows += [SELF]
    return "\n".join(rows)


def apply_patch(base, patch):
    if not isinstance(patch, dict) or not patch.keys() <= TASKS.keys():
        raise ValueError("неизвестный модуль")
    if len(json.dumps(patch, ensure_ascii=False).encode()) > 6000:
        raise ValueError("превышен размер")
    merged = {}
    for key, (_, visible, other, _) in TASKS.items():
        changes = patch.get(key, {})
        if not isinstance(changes, dict) or not changes.keys() <= (visible | other).keys():
            raise ValueError("неизвестная функция " + key)
        if not all(isinstance(s, str) for s in changes.values()):
            raise ValueError("тело функции должно быть строкой")
        merged[key] = base.get(key, {}) | changes
    return merged


def contract(data):
    if not isinstance(data, dict) or data.keys() != TASKS.keys():
        raise ValueError("нужны все модули")
    for key, items in data.items():
        if not 1 <= len(items) <= 3:
            raise ValueError("1..3 проверки на модуль")
        for fn, x, y in items:
            if fn not in TASKS[key][1] | TASKS[key][2] or not all(
                type(n) is int and 0 <= n <= MAX for n in (x, y)
            ):
                raise ValueError("неверная проверка")
    return data


def handle(log, mode, review, args, data):
    command = args[0]
    done = {r["args"][0]: r["data"] for r in log if r["ok"]}
    if not done and args == ["start"]:
        return packet(mode)
    if "start" not in done or "final" in done:
        raise ValueError("нет активной сессии")
    if command == "read" and len(args) == 2 and args[1] in TASKS:
        if sum(r["args"][0] == "read" for r in log) >= 2:
            raise ValueError("лимит read")
        return render(TASKS[args[1]][2])
    if command == "contract" and mode == "self" and "contract" not in done:
        contract(data)
        return "OK"
    if mode == "self" and "contract" not in done:
        raise ValueError("сначала contract")
    extra = FIXED if mode == "fixed" else done.get("contract", {})
    if command == "first" and "first" not in done:
        edits = apply_patch({}, data)
        if data.keys() != TASKS.keys():
            raise ValueError("нужны все модули")
        return json.dumps({k: feedback(k, edits[k], extra.get(k, []), review) for k in TASKS})
    if command == "final" and "first" in done:
        apply_patch(done["first"], data["patch"])
        if not isinstance(data["accept"], list) or not set(data["accept"]) <= TASKS.keys():
            raise ValueError("неверный список accept")
        return "OK"
    raise ValueError("проверь порядок команд")


def play(seat, path, args, handler=handle, cells=CELLS):
    now = time.time_ns()
    log = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    if len(log) >= 6 or (log and now - log[0]["end"] > 240*10**9):
        sys.exit("лимит сессии")
    needs_data = args[0] in ("contract", "first", "final") or (
        args[0] == "check" and cells[seat][0] == "self")
    raw = sys.stdin.read() if needs_data else ""
    data = None
    try:
        data = json.loads(raw) if raw else None
        reply = handler(log, *cells[seat], args, data)
        ok = True
    except (ValueError, KeyError, TypeError) as exc:
        ok, reply = False, str(exc)
    with path.open("a") as out:
        out.write(json.dumps(dict(start=now, end=time.time_ns(), args=args, raw=raw, data=data,
                                  reply=reply, ok=ok), ensure_ascii=False)+"\n")
    print(reply)
