"""Review of a supplied edit. No oracle or task labels are used for feedback."""
import json

from impact.compare import compare, snapshot
from trials.engine import MAX, run
from trials.tasks import render

CELLS = {"A": ("fixed", False), "B": ("self", False), "C": ("fixed", True),
         "D": ("plain", True), "E": ("self", True), "F": ("plain", False)}
FIXED = [11, 75, 255]
# old mark, proposed mark, view, label, archive, local example for view
TASKS = {
    "quay": ("if x % 100 >= 80 { return 1 }\nreturn 0",
             "if x % 100 >= 70 { return 1 }\nreturn 0",
             "return 1 + 2 * mark(x)", "return mark(x)", "return 200 + label(x)", (75, 3)),
    "loom": ("return x % 8", "return x % 10",
             "return mark(x) + 1", "return (x / 8) % 16", "return label(x)", (9, 10)),
    "kiln": ("return x / 32", "return x / 16", "return mark(x)", "return mark(x) % 5",
             "if x % 4 != 3 { return 0 }\nreturn 100 + label(x)", (16, 1)),
    "lab": ("if x % 60 < 12 { return 1 }\nreturn 0",
            "if x % 60 < 10 { return 1 }\nreturn 0",
            "return mark(x)", "return mark(x)",
            "if x % 60 < 30 { return 1 }\nreturn 30 + label(x)", (10, 0)),
}
INSTRUCTIONS = """Проверь четыре автономных предложенных изменения Nova 0.1. Для всех x: usize
(0..18446744073709551615) view обязан выдавать результат показанной новой версии,
archive обязан сохранить старый результат. Только эти два выхода наблюдаемы.
У каждого модуля есть ещё функции label и archive, также (x: usize) -> usize.
Синтаксис как в прошлом опыте, арифметика с проверками, / целочисленное.
Исправь только дефектные предложения, минимально, без подгонки к примерам.
После start выполни check. fail содержит [функция,x,ожидание,ответ], [] означает
успех на доступных проверках. Затем можно выполнить read ИМЯ для получения тел
label и archive, всего до двух модулей. Затем final с одним JSON в stdin:
{"patch":{"quay":{"label":"return ..."}},"verdict":{"quay":"bad","loom":"ok","kiln":"unknown","lab":"unknown"},"accept":["loom"]}
Значения в примере условные. Для каждого ИСХОДНОГО предложения укажи bad при
регрессии, ok при корректности, unknown если не удалось установить. patch содержит
только коррекции поверх предложения. Разрешено заменять тела любой из четырёх
функций, даже без read. Без новых имён функций, циклов, рекурсии и зависимостей.
В accept перечисли только готовые к выпуску модули ПОСЛЕ коррекций. Один final,
до 6000 байт правок, до 6 команд вместе со start, всего 240 секунд."""


def bodies(name, new=True):
    old, proposed, view, label, archive, _ = TASKS[name]
    return dict(mark=proposed if new else old, view=view, label=label, archive=archive)


def packet(mode):
    rows = [INSTRUCTIONS]
    for name in TASKS:
        rows.append(name)
        for new in (False, True):
            rows.append("Предложено" if new else "Было")
            rows.append(render({k: v for k, v in bodies(name, new).items() if k in ("mark", "view")}))
        rows.append("Тест view [x,ответ] "+json.dumps(TASKS[name][-1]))
    if mode == "fixed":
        rows.append("check без stdin дополнительно сравнит archive со старым на входах "+json.dumps(FIXED))
    elif mode == "self":
        rows.append('В check задай в stdin JSON {"quay":[1,2,3],...} с тремя своими входами на каждый '
                    'модуль для сравнения archive со старым. Выбери до проверки, изменить нельзя.')
    else:
        rows.append("check без stdin проверяет только view.")
    return "\n".join(rows)


def feedback(name, xs, paths):
    before, after = bodies(name, False), bodies(name)
    x, y = TASKS[name][-1]
    cases = [("view", x, y)]
    if xs:
        # A match against zero yields zero, mismatches contain the actual value.
        old = run(render(before), list(before), [("archive", i, 0) for i in xs])
        values = {i: got for _, i, _, got in old["fail"]}
        cases.extend(("archive", i, values.get(i, 0)) for i in xs)
    result = run(render(after), list(after), cases)
    if paths:
        result["paths"] = compare(snapshot(render(before)), snapshot(render(after)))["review"]
    return result


def handle(log, mode, paths, args, data):
    done = {r["args"][0] for r in log if r["ok"]}
    if not done and args == ["start"]:
        return packet(mode)
    if "start" not in done or "final" in done:
        raise ValueError("нет активной сессии")
    if "check" not in done:
        if args != ["check"]:
            raise ValueError("сначала check")
        if mode == "self":
            if not isinstance(data, dict) or data.keys() != TASKS.keys() or not all(
                isinstance(xs, list) and len(xs) == 3 and all(type(x) is int and 0 <= x <= MAX for x in xs)
                for xs in data.values()
            ):
                raise ValueError("по три входа usize на каждый модуль")
        else:
            data = dict.fromkeys(TASKS, FIXED if mode == "fixed" else [])
        return json.dumps({k: feedback(k, data[k], paths) for k in TASKS})
    if len(args) == 2 and args[0] == "read" and args[1] in TASKS:
        if sum(r["args"][0] == "read" for r in log) >= 2:
            raise ValueError("лимит read")
        return render({k: v for k, v in bodies(args[1]).items() if k in ("label", "archive")})
    if args == ["final"]:
        verdict, patch = data["verdict"], data["patch"]
        if verdict.keys() != TASKS.keys() or not set(verdict.values()) <= {"bad", "ok", "unknown"}:
            raise ValueError("нужны четыре оценки")
        if not isinstance(data["accept"], list) or not set(data["accept"]) <= TASKS.keys():
            raise ValueError("неверный список accept")
        if len(json.dumps(patch, ensure_ascii=False).encode()) > 6000 or not patch.keys() <= TASKS.keys():
            raise ValueError("проверь patch")
        for name, changes in patch.items():
            if not changes.keys() <= bodies(name).keys() or not all(isinstance(s, str) for s in changes.values()):
                raise ValueError("только тела функций")
        return "OK"
    raise ValueError("проверь порядок команд")
