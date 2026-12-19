"""Public tasks. Only the second packet depends on the assigned aid."""
from dataclasses import dataclass
import json
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.play import play
from trials.tasks import render


@dataclass(frozen=True)
class Case:
    before: str
    after: str
    consumer: str
    change: tuple | None = None
    limit: int = 2047

    def sources(self):
        return tuple(render(dict(core=body, output=self.consumer)).encode()
                     for body in (self.before, self.after))


def rate(condition, old, new, consumer, change=None, limit=2047):
    def body(value):
        return f"if {condition} {{ return {value} }}\nreturn x % 19 + 1"
    return Case(body(old), body(new), consumer, change, limit)


TASKS = {
    "dune": rate("x == 361", 4, 9, "return core(x) + core(x / 3)", (361, 11, 16)),
    "port": rate("x % 139 == 87", 3, 4, "return core((x / 7) % 101 + 91) + 2"),
    "fern": Case("if x == 571 { return 0 }\nreturn 1",
                 "\nif x == 571 { return 0 }\nreturn 1",
                 "let v = core(x)\nreturn 91 / v"),
    "larch": rate("x % 97 == 41", 11, 12,
                  "let v = core(x % 211)\nreturn v * ((x / 211) % 3) / 8"),
    "quay": rate("x == 779", 6, 10, "return core(x) + core(x / 4)", (779, 11, 15)),
    "lake": rate("x % 349 == 281", 5, 6, "return core(x / 11) + 2", limit=4095),
    "soil": rate("x % 83 == 22", 2, 6, "let v = core(x % 251)\nreturn (v + core(x)) % 4"),
    "bloom": rate("x == 112", 7, 8, "return core(x) % 8", (112, 7, 8)),
    "reed": rate("x % 73 == 44", 10, 11,
                 "if x % 61 == 35 { return core(x) }\nreturn 7", limit=4095),
    "veil": rate("x % 53 == 37", 13, 14,
                 "if x % 67 == 15 { return core(x) }\nreturn 3"),
    "gate": rate("x % 91 == 12", 8, 15,
                 "let v = core(x % 71 + 61)\nreturn v % 7 + core(x / 6) % 7", limit=4095),
    "mill": rate("x == 287", 7, 9,
                 "let v = core(x / 7)\nreturn v * ((x % 7) / 6)", (2015, 7, 9)),
}


def assign():
    rng = Random(190612)
    for seats, rev in (("ABCDEF", False), ("GHIJKL", True)):
        modes = ["read", "read", "short", "short", "full", "full"]
        rng.shuffle(modes)
        for seat, mode in zip(seats, modes, strict=True):
            yield seat, (mode, rev)


CELLS = dict(assign())

INTRO = """Ревью 12 независимых изменений Nova. Во всех функциях один параметр x: usize и
результат usize, целые 64 бита без знака. / целочисленное, % остаток, переполнение
или деление на ноль останавливает программу. Сравниваем только output(x). Важны
как число, так и причина и координаты первой остановки. Строки идут подряд,
поэтому вставка пустой строки в core сдвигает координаты и в output.
В каждом модуле ниже дано старое и новое тело core и неизменное тело output.
Требование '=' означает сохранить исход на ВСЕХ целых x указанного диапазона
включительно. Тройка X OLD NEW означает строго OLD → NEW на X и сохранить всё
остальное на этом диапазоне. Изменения в core сами по себе допустимы.
Подай first через stdin, один JSON вида {"имя":целое,...} для ВСЕХ модулей.
-1 = принять, -2 = отклонить без примера, иначе число >=0 = отклонить с примером
входа x для output, где нарушено требование (любой подходящий). Желательно
дать пример для каждого отклонения. После first будут инструкции для final.
240 с и 6 команд со start, до 6000 токенов выдачи. Не запускай вычисления."""
END = """Ещё раз сверь каждое решение с условиями. Подай final в том же формате.
Учитывай, что наблюдаемые различия могут требоваться. Проверяй границы."""
NOTE = """Данные исполнения output только на 0…2047. unknown означает отказ анализа.
inconclusive означает, что короткий поиск не нашёл разницы. difference даёт
один пример. same-on-domain означает совпадение на 0…2047. В задачах с тройкой
matches-on-domain и violation относятся к условию на 0…2047. required показывает,
выполнена ли тройка. examples содержит прочие отличия. changed — число отличий."""


def packet(rev):
    lines = [INTRO]
    for name in (reversed(TASKS) if rev else TASKS):
        t = TASKS[name]
        rule = " ".join(map(str, t.change)) if t.change else "="
        lines.append(f"{name} 0…{t.limit} {rule}\ncore было\n{t.before}\ncore стало\n{t.after}"
                     f"\noutput\n{t.consumer}")
    return "\n\n".join(lines)


def followup(mode, rev):
    if mode == "read":
        return END
    items = json.loads((HERE/"reports.json").read_text())[mode]
    rows = [name+" "+json.dumps(items[name], separators=(",", ":"))
            for name in (reversed(TASKS) if rev else TASKS)]
    return "\n".join([NOTE, *rows, END])


def handle(log, mode, rev, args, data):
    done = [event["args"][0] for event in log if event["ok"]]
    if not done and args == ["start"]:
        return packet(rev)
    if (done, args) not in [(["start"], ["first"]), (["start", "first"], ["final"])]:
        raise ValueError("нарушен порядок команд")
    if not isinstance(data, dict) or data.keys() != TASKS.keys() or not all(
            type(x) is int and -2 <= x <= TASKS[k].limit for k, x in data.items()):
        raise ValueError("нужен JSON с решением в допустимом диапазоне для каждого модуля")
    return followup(mode, rev) if args == ["first"] else "Ответы приняты."


if __name__ == "__main__":
    seat, path, *args = sys.argv[1:]
    play(seat, Path(path), args, handle, CELLS)
