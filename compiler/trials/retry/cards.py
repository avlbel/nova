"""Source versions and exact, simultaneous line edits for the two private tasks."""
from hashlib import sha256
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
SEED = 29101
FORMS = ("full", "rcs", "zero", "lines")
COMMAND = "python3 -BS nova/compiler/trials/retry/desk.py work/wq291"
FILES = {"W": "edit/solutions/nova1/wallet.nova", "Q": "queue/solutions/nova2/queue.nova"}
ZONES = {"W": [(185, 207), (237, 275)], "Q": [(53, 68)]}
WINDOW = {"W": (185, 275), "Q": (48, 69)}
TTL = (4, 2, 5, 4, 2, 5)
DAILY = (450, 300, 600, 555, 480, 750)
MULT = (65539, 65543, 65551, 65557, 65563, 65579)
KEY = ("b", "(a + b) % width", "(a + 1) % width")
BUDGET = 3

PROMPT = """Участвуй в опыте как независимый программист. Две задачи Nova. Из /workspace через functions.exec и tools.exec_command запускай ТОЛЬКО команду
{cmd} card
по одному вызову за раз. Печатай весь stdout (max_output_tokens:6000), никаких других команд, чтений файлов, поиска, делегирования или подсказок. Каждый раз меняй только последний аргумент card на нужное действие. Действия:
card — текущая задача и исходник. Прочти перед каждой задачей.
edit — передай весь патч через stdin в таком виде (добавь к edit текст от << до последнего PATCH включительно)
<<'PATCH'
<<<
старая строка
===
новые строки
>>>
PATCH
Повторяй блок <<< до >>> подряд в том же патче. Полные строки, точные отступы, без номеров. Старый фрагмент однозначен среди разрешённых строк текущей версии. Все замены одновременные. Не добавляй пустых строк между блоками.
При STALE вызови update. Это новая версия исходного файла БЕЗ твоего патча. Повтори задание на ней, сохрани чужие правки. Может прийти весь файл, разница от первого текста или участок с актуальными строками. Команда again выдаст весь текущий файл при необходимости. При ошибке пришли весь исправленный патч заново, до трёх edit на версию. Не меняй интерфейс, не подгоняй под тесты. После NEXT начни вторую задачу с card, после END ответь только «готово»."""

TASK = {
    "W": """Wallet. Правь только reserve и dispatch (185–207, 237–275). Два изменения.
1. При успешном резерве на сумму от 100 включительно дай ещё два события сверх базового срока в ТЕКУЩЕЙ версии. Сохрани этот срок для меньшей суммы.
2. Добавь op 11, снять часть резерва. amount это снимаемая сумма. Приоритеты отказа: закрыт 1, нет активного резерва 12, ноль 2, больше удержанного 13. Разрешено при заморозке. При успехе вычти из удержанного без списания со счёта. Если снято всё, очисти резерв как при release, иначе сохрани билет и оставшийся срок. Обычная обработка времени до операции, ровно один accept или reject. Остальное сохрани. Поля допускают присваивание у var, числа usize.""",
    "Q": """Queue. Правь только строки 53–68, обработку операций 5, 7 и 6. Задание готово, когда у него нет зависимости или прежний родитель уже не жив (см. операцию 3).
1. Операция 7 возвращает id только живого готового задания из закладки b, иначе 0. Не перемещай его, не очищай закладку. У операции 5 сохраняется старое поведение даже для заблокированного.
2. Операция 6 ищет по тому же ключу, что и в ТЕКУЩЕМ исходнике в ветке op == 6. Если найдено живое готовое задание, верни его id и перемести его в хвост, сохрани остальные в порядке, не меняй идентичность, зависимости и закладки. Иначе 0 без перемещения. Сохрани O(1) на эти операции. Нулевой слот — страж двусвязного списка. Можно писать q[i].next = j и т.п., локальные let неизменяемы, var изменяемы. Остальное сохрани.""",
}


def schedule():
    seats = [(b, "QW" if b % 2 else "WQ", f) for b in range(6) for f in FORMS]
    Random(SEED).shuffle(seats)
    return {f"p{i:02d}": role for i, role in enumerate(seats)}


def instruction(seat):
    assert seat in schedule()
    return PROMPT.format(cmd=COMMAND + " " + seat)


def digest(data):
    return sha256(data).hexdigest()


def config(task, block):
    if block == -1:
        return (3, 500) if task == "W" else (0, 65537)
    assert block in range(6)
    return (TTL[block], DAILY[block]) if task == "W" else (1 + block % 3, MULT[block])


def source(task, block):
    raw = (COMPILER / FILES[task]).read_bytes()
    if block == -1:
        return raw
    first, second = config(task, block)
    if task == "W":
        edits = [("daily: 500,", f"daily: {second},"),
                 ("s.remaining = 3", f"s.remaining = {first}")]
    else:
        edits = [("hash * 65537", f"hash * {second}"),
                 ("if op == 6 {\n            result = q[at].id",
                  "if op == 6 {\n            result = q[slots[" + KEY[first-1] + "]].id")]
    for old, new in edits:
        assert raw.count(old.encode()) == 1
        raw = raw.replace(old.encode(), new.encode())
    return raw


def excerpt(raw, lo, hi):
    return b"".join(raw.splitlines(True)[lo-1:hi])


def edit(task, raw, patch):
    if not patch or len(patch.encode()) > 8192 or "\r" in patch or "\x00" in patch:
        raise ValueError("пустой, слишком длинный или неверный патч")
    chunks = patch.split("\n")
    if chunks[-1] == "":
        chunks.pop()
    lines = raw.decode().splitlines(True)
    changes = []
    pos = 0
    while pos < len(chunks):
        if chunks[pos] != "<<<":
            raise ValueError("ожидается <<<")
        try:
            mid = chunks.index("===", pos + 1)
            end = chunks.index(">>>", mid + 1)
        except ValueError:
            raise ValueError("ожидаются === и >>>") from None
        before = [s + "\n" for s in chunks[pos+1:mid]]
        after = [s + "\n" for s in chunks[mid+1:end]]
        positions = [i for lo, hi in ZONES[task] for i in range(lo-1, hi-len(before)+1)
                     if lines[i:i+len(before)] == before]
        if not before or len(positions) != 1:
            raise ValueError(f"блок {len(changes)+1}, совпадений {len(positions)}")
        i, = positions
        changes.append((i, i + len(before), after))
        pos = end + 1
    changes.sort()
    if any(a[1] > b[0] for a, b in zip(changes, changes[1:])):
        raise ValueError("пересечение замен")
    for start, end, new in reversed(changes):
        lines[start:end] = new
    changed = "".join(lines).encode()
    if changed == raw:
        raise ValueError("нет изменения")
    return changed
