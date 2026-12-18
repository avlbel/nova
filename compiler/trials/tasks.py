"""Public requirements and edit surface. Each task is a standalone Nova 0.1 unit."""
TASKS = {
    "sensor": (
        "Теперь live выдаёт уровни 1,2,3,4 для младшего байта в интервалах "
        "0..39,40..127,128..191,192..255 соответственно. screen должен по-прежнему "
        "выводить удвоенный live. archive обязан сохранить историческое значение "
        "10 плюс номер четверти младшего байта (от 0 до 3).",
        {"band": "return (x % 256) / 64", "live": "return band(x) + 1"},
        {"archive": "return 10 + band(x)", "screen": "return live(x) * 2"},
        [("live", 0, 1), ("live", 39, 1), ("live", 40, 2), ("live", 64, 2),
         ("live", 128, 3), ("live", 192, 4)]),
    "boxes": (
        "Теперь boxes считает коробки по 12 штук, округляя непустой остаток вверх. "
        "reserve должен выделять по 3 места на каждую такую коробку. docket обязан "
        "сохранить прежнее число ПОЛНЫХ коробок по модулю 7.",
        {"units": "return x / 12", "boxes": "return units(x)"},
        {"reserve": "return units(x) * 3", "docket": "return boxes(x) % 7"},
        [("boxes", 0, 0), ("boxes", 1, 1), ("boxes", 12, 1), ("boxes", 13, 2),
         ("boxes", 24, 2)]),
    "clock": (
        "x — минуты с начала отсчёта. display теперь показывает время на 90 минут вперёд "
        "в пределах суток, код часы*100+минуты. alarm обязан выдавать час нового времени "
        "(0..23), backup — прежний код часы*100+минуты без сдвига.",
        {"minute": "return x % 1440",
         "display": "let t = minute(x)\nreturn (t / 60) * 100 + t % 60"},
        {"alarm": "return minute(x) / 60", "backup": "return display(x)"},
        [("display", 0, 130), ("display", 30, 200), ("display", 60, 230),
         ("display", 1350, 0), ("display", 1439, 129)]),
    "tag": (
        "Пусть v — младшие четыре бита x. publish теперь выдаёт 0 при v=0, иначе 16-v. "
        "cache обязан по-прежнему возвращать следующие четыре бита x.",
        {"nibble": "return x % 16", "publish": "return nibble(x)"},
        {"cache": "return (x / 16) % 16"},
        [("publish", 0, 0), ("publish", 1, 15), ("publish", 7, 9), ("publish", 15, 1),
         ("publish", 16, 0)]),
}


def render(bodies):
    return "".join(f"fn {name}(x: usize) -> usize {{\n{body}\n}}\n" for name, body in bodies.items())


def source(task, edits):
    _, visible, other, _ = TASKS[task]
    bodies = visible | other
    if not edits.keys() <= bodies.keys() or not all(isinstance(s, str) for s in edits.values()):
        raise ValueError("use only listed function names and string bodies")
    return render(bodies | edits)
