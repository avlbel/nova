"""Fresh reviews. Only the presence of the when fields varies within each block."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.compare import compare, snapshot
from impact.guards.extract import extract
from trials.engine import MAX
from trials.play import play
from trials.rare.play import REVIEW, feedback, finish
from trials.tasks import render


def schedule():
    rng = random.Random(3103)
    result = {}
    for block, reverse in (("ABCDEF", False), ("GHIJKL", True)):
        flags = [False]*3 + [True]*3
        rng.shuffle(flags)
        result.update((seat, ("guards" if flag else "paths", reverse))
                      for seat, flag in zip(block, flags))
    return result


CELLS = schedule()
# Old unit, proposal, live, link, legacy, example of the new live.
TASKS = {
    "arch": ("return x % 80", "if x % 80 == 23 { return 24 }\nreturn x % 80",
             "return unit(x)", "return unit(x)",
             "if (x / 80) % 7 != 5 { return 900 }\nreturn 10 + link(x)", (23, 24)),
    "bay": ("return x % 48", "if x % 48 == 9 { return 25 }\nreturn x % 48",
            "return unit(x)", "return unit(x) % 8", "return 40 + link(x)", (9, 25)),
    "coil": ("return x % 40", "if x % 40 == 11 { return 15 }\nreturn x % 40",
             "return unit(x)", "return unit(x)",
             "if (x / 40) % 9 == 6 { return 100 + link(x) }\nreturn link(x) % 4", (11, 15)),
    "drum": ("return x % 90", "if x % 90 == 72 { return 73 }\nreturn x % 90",
             "return unit(x)", "return unit(x % 60)", "return 300 + link(x)", (72, 73)),
    "elm": ("if x % 120 >= 83 { return 1 }\nreturn 0",
            "if x % 120 >= 82 { return 1 }\nreturn 0", "return unit(x)", "return unit(x)",
            "if x % 120 > 60 { return 30 }\nreturn 33 + link(x)", (82, 1)),
    "flint": ("if x % 96 >= 54 { return 1 }\nreturn 0",
              "if x % 96 >= 53 { return 1 }\nreturn 0", "return unit(x)",
              "if (x / 96) % 3 != 1 { return 2 }\nreturn unit(x)",
              "if x % 480 >= 384 { return link(x) }\nreturn 20", (53, 1)),
    "glow": ("return x % 52", "if x % 52 == 19 { return 20 }\nreturn x % 52",
             "return unit(x)", "return (x / 8) % 32", "return link(x)", (19, 20)),
    "hull": ("return x % 72", "if x % 72 == 17 { return 22 }\nreturn x % 72",
             "return unit(x)", "return unit((x / 3) % 72)", "return 500 + link(x)", (17, 22)),
}


def bodies(name, new=True):
    old, proposed, live, link, legacy, _ = TASKS[name]
    return dict(unit=proposed if new else old, live=live, link=link, legacy=legacy)


def summary(name, mode):
    a, b = render(bodies(name, False)), render(bodies(name))
    obj = extract(a, b, "legacy", "unit").summary()
    if obj["status"] == "unknown":
        path = compare(snapshot(a), snapshot(b))["review"].get("legacy")
        obj["candidate"] = path[::-1] if path else None
    elif mode == "paths":
        for route in obj["routes"]:
            del route["when"]
    return obj


INSTRUCTIONS = """Проверь восемь независимых модулей Nova. У каждого четыре функции (x: usize) -> usize.
Для любого x от 0 до 18446744073709551615 нужно сохранить прежний результат legacy.
Второй наблюдаемый выход live должен выдавать результат предложенной версии.
Патч меняет только unit. / целочисленное, % остаток, переполнение останавливает программу.
В сводке пути от legacy до unit. when, если указано, задаёт условие входа в unit.
Достижение вызова само по себе не доказывает изменения выхода. При unknown условие
неизвестно, candidate лишь возможный путь. При known и пустом routes пути нет.
Сейчас вызови contract с JSON в stdin {"ИМЯ":[1,2,3],...}, по три РАЗНЫХ x на
каждый модуль для проверки legacy. Ожидания вычислит старая версия. После подачи
изменять проверки нельзя. Остальные инструкции придут в ответ. Всего 240 секунд,
6 команд со start, до 4096 токенов ответов стенда за сессию."""


def packet(mode, reverse, summaries=True):
    rows = [INSTRUCTIONS]
    for name in (reversed(TASKS) if reverse else TASKS):
        old, proposed, live, *_ = TASKS[name]
        rows.extend([name, "Было", render(dict(unit=old, live=live)),
                     "Предложено", render(dict(unit=proposed))])
        if summaries:
            rows.append(json.dumps(summary(name, mode), separators=(",", ":")))
    return "\n".join(rows)


def handle(log, mode, reverse, args, data):
    done = [r["args"][0] for r in log if r["ok"]]
    if not done and args == ["start"]:
        return packet(mode, reverse)
    if not done or "final" in done:
        raise ValueError("нет активной сессии")
    if done == ["start"]:
        if args != ["contract"] or not isinstance(data, dict) or data.keys() != TASKS.keys() or not all(
            isinstance(xs, list) and len(xs) == 3 and
            all(type(x) is int and 0 <= x <= MAX for x in xs) and len(set(xs)) == 3
            for xs in data.values()
        ):
            raise ValueError("нужен contract с тремя разными usize на каждый модуль")
        names = reversed(TASKS) if reverse else TASKS
        report = {k: feedback(k, data[k], False, TASKS, bodies) for k in names}
        return REVIEW.replace("всех шести", "всех восьми") + "\n" + json.dumps(report)
    return finish(done, args, data, TASKS, bodies)


if __name__ == "__main__":
    play(sys.argv[1], Path(sys.argv[2]), sys.argv[3:], handle, CELLS)
