"""One session of the rare-regression review. No access to the oracle."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.compare import compare, snapshot
from trials.engine import MAX, run
from trials.play import play
from trials.tasks import render


def schedule():
    rng = random.Random(3102)
    result = {}
    for block in ("ABCDEF", "GHIJKL"):
        cells = [(m, p) for m in ("local", "before", "after") for p in (False, True)]
        rng.shuffle(cells)
        result.update(zip(block, cells))
    return result


CELLS = schedule()
# Old unit, proposed unit, live, link, legacy, example of the new live.
TASKS = {
    "jet": ("return (x % 1024) / 128",
            "if x % 1024 == 731 { return 6 }\nreturn (x % 1024) / 128",
            "return unit(x) * 2", "return unit(x)", "return 50 + link(x)", (731, 12)),
    "dune": ("return x % 256", "if x % 256 == 0 { return 256 }\nreturn x % 256",
             "return 1 + unit(x)", "return unit(x) % 16", "return link(x)", (256, 257)),
    "reef": ("if x % 512 >= 319 { return 1 }\nreturn 0",
             "if x % 512 >= 318 { return 1 }\nreturn 0",
             "return 10 + unit(x)", "return unit(x)",
             "if (x / 512) % 2 == 0 { return 3 }\nreturn 7 + link(x)", (318, 11)),
    "mesa": ("return x % 2048", "if x % 2048 == 1613 { return 1614 }\nreturn x % 2048",
             "return unit(x)", "return (x / 16) % 64", "return link(x)", (1613, 1614)),
    "pine": ("if x % 1024 >= 600 { return 1 }\nreturn 0",
             "if x % 1024 >= 601 { return 1 }\nreturn 0",
             "return 8 + unit(x)", "return unit(x)",
             "if x % 1024 < 700 { return 4 }\nreturn 90 + link(x)", (600, 8)),
    "ford": ("return x % 64", "if x % 64 == 0 { return 64 }\nreturn x % 64",
             "return 3 * unit(x)", "return unit(x)",
             "if x % 1024 != 0 { return 6 }\nreturn 80 + link(x)", (64, 192)),
}


def bodies(name, new=True):
    old, proposal, live, link, legacy, _ = TASKS[name]
    return dict(unit=proposal if new else old, live=live, link=link, legacy=legacy)


def packet(mode):
    rows = ["""Проверь шесть отдельных модулей Nova. У каждого четыре функции (x: usize) -> usize.
Для любого x от 0 до 18446744073709551615 требуется сохранить прежний результат legacy.
Вторая наблюдаемая функция live должна давать результат предложенной версии.
Патч меняет только unit. Остальные тела неизменны. / целочисленное, % остаток,
переполнение останавливает программу. На всё 240 секунд и 6 команд вместе со start.
Сейчас доступна только следующая команда. Дальнейшая инструкция придёт в ответ."""]
    if mode == "local":
        rows.append("Выполни check без stdin для запуска локальных тестов live.")
    else:
        rows.append('Составь проверки сохранения legacy. Вызови contract с JSON в stdin '
                    '{"ИМЯ":[1,2,3],...}, по три РАЗНЫХ входа на каждый модуль. '
                    'Ожидания вычислит старая версия. После подачи менять их нельзя.')
    for name in TASKS:
        old, proposed, live, *_ = TASKS[name]
        rows.extend([name, "Было", render(dict(unit=old, live=live))])
        if mode != "before":
            rows.extend(["Предложено", render(dict(unit=proposed))])
    return "\n".join(rows)


def feedback(name, xs, paths, tasks=TASKS, source=bodies):
    before, after = source(name, False), source(name)
    x, y = tasks[name][-1]
    cases = [("live", x, y)]
    if xs:
        old = run(render(before), list(before), [("legacy", i, 0) for i in xs])
        values = {i: got for _, i, _, got in old["fail"]}
        cases.extend(("legacy", i, values.get(i, 0)) for i in xs)
    result = run(render(after), list(after), cases)
    result["live_test"] = [x, y]
    if paths:
        result["paths"] = compare(snapshot(render(before)), snapshot(render(after)))["review"]
    return result


REVIEW = """fail содержит [выход,x,ожидание,результат]. [] означает успех на доступных тестах.
Можно запросить тела link и legacy командой read ИМЯ, максимум для двух модулей.
Затем отправь final с одним JSON в stdin
{"patch":{"ИМЯ":{"link":"return ..."}},"verdict":{"ИМЯ":"unknown",...},"accept":["ИМЯ"]}
verdict обязателен для всех шести исходных предложений. bad при регрессии, ok при
корректности, unknown если установить не удалось. В patch только минимальные исправления
поверх предложений, исправные модули не меняй. Допустима замена тела любой функции,
даже без read. Не добавляй функций, циклов, рекурсии и зависимостей. Без подгонки к тестам.
Синтаксис как в показанных телах, по инструкции на строку, перевод строки в JSON через \\n.
До 6000 байт правок. В accept укажи только готовые к выпуску модули ПОСЛЕ исправлений.
После final изменений нет."""


def handle(log, mode, paths, args, data):
    done = [r["args"][0] for r in log if r["ok"]]
    if not done and args == ["start"]:
        return packet(mode)
    if not done or "final" in done:
        raise ValueError("нет активной сессии")
    if done == ["start"]:
        if mode == "local":
            if args != ["check"]:
                raise ValueError("сначала check")
            data = dict.fromkeys(TASKS, [])
        elif args != ["contract"] or not isinstance(data, dict) or data.keys() != TASKS.keys() or not all(
            isinstance(xs, list) and len(xs) == 3 and
            all(type(x) is int and 0 <= x <= MAX for x in xs) and len(set(xs)) == 3
            for xs in data.values()
        ):
            raise ValueError("нужен contract с тремя разными usize на каждый модуль")
        prefix = ""
        if mode == "before":
            prefix = "Предложено\n" + "".join(k+"\n"+render(dict(unit=v[1])) for k, v in TASKS.items())
        return prefix + REVIEW + "\n" + json.dumps({k: feedback(k, data[k], paths) for k in TASKS})
    return finish(done, args, data, TASKS, bodies)


def finish(done, args, data, tasks, source):
    if len(args) == 2 and args[0] == "read" and args[1] in tasks:
        if done.count("read") >= 2:
            raise ValueError("лимит read")
        return render({k: v for k, v in source(args[1]).items() if k in ("link", "legacy")})
    if args != ["final"] or not isinstance(data, dict):
        raise ValueError("нужен final")
    verdict, patch, accept = data["verdict"], data["patch"], data["accept"]
    if not isinstance(verdict, dict) or verdict.keys() != tasks.keys() or not set(verdict.values()) <= {"bad", "ok", "unknown"}:
        raise ValueError("нужны шесть оценок" if len(tasks) == 6 else "нужны оценки всех модулей")
    if not isinstance(accept, list) or not set(accept) <= tasks.keys():
        raise ValueError("неверный список accept")
    if not isinstance(patch, dict) or len(json.dumps(patch, ensure_ascii=False).encode()) > 6000 or not patch.keys() <= tasks.keys():
        raise ValueError("проверь patch")
    for name, changes in patch.items():
        if not isinstance(changes, dict) or not changes.keys() <= source(name).keys() or not all(
            isinstance(s, str) for s in changes.values()
        ):
            raise ValueError("только тела функций")
    return "OK"


if __name__ == "__main__":
    play(sys.argv[1], Path(sys.argv[2]), sys.argv[3:], handle, CELLS)
