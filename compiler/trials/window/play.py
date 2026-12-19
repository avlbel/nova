"""Public interface. The source menu and hints share the same token allowance."""
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.play import play
from trials.review.play import Case

BUDGET = 360


def task(body, change=None, limit=2047):
    before = "if x == 157 { return 12 }\nreturn x % 11 + 1"
    return Case(before, before.replace("return 12", "return 15"), body, change, limit)


TASKS = {
    "ash": task("let base = core(x)\nlet carry = core(x / 5)\n"
                "let points = base * 2\nreturn points + carry % 9", (157, 25, 31)),
    "birch": task("let base = core(x)\nlet carry = core(x / 5)\n"
                  "let points = base * 2\nreturn points + carry % 3", (157, 25, 31)),
    "cape": task("let tier = core(x % 203)\nlet band = (x / 203) % 5\n"
                 "let code = tier % 3\nreturn code + band"),
    "delta": task("let tier = core(x % 203)\nlet band = (x / 203) % 5\n"
                  "let code = tier + band\nreturn code / 17"),
    "ember": task("let divisor = core(x)\nlet normalized = divisor % 15\n"
                  "let price = 91 / normalized\nreturn price + x % 4"),
    "frost": task("let fee = core(x % 163)\nlet block = x / 163\n"
                  "let scale = block * 16 + 1\nreturn fee / scale", (157, 12, 15)),
    "grain": task("let price = core(x / 17)\nlet digit = price % 3\n"
                  "let weight = x % 17 + 1\nreturn digit * weight", limit=4095),
    "hazel": task("let price = core(x / 17)\nlet digit = price % 5\n"
                  "let weight = x % 17 + 1\nreturn digit * weight", limit=4095),
    "ink": task("let group = x / 233\nif group == 4 { return core(x % 233) }\nreturn 7"),
    "jade": task("let id = x % 233\nif id == 157 { return 7 }\nreturn core(x % 233)"),
    "knoll": task("let cost = core(x / 6)\nlet slot = (x % 6) / 5\n"
                  "let unit = cost % 5\nreturn unit * slot", (947, 2, 3)),
    "lime": task("let cost = core(x / 6)\nlet slot = (x % 6) / 5\n"
                 "let unit = cost / 3\nreturn unit * slot", (947, 4, 5)),
}


def assign():
    rng = Random(19122026)
    for i, seats in enumerate(("ABCD", "EFGH", "IJKL")):
        modes = ["read", "short", "full", "all"]
        rng.shuffle(modes)
        for seat, mode in zip(seats, modes, strict=True):
            yield seat, (mode, i)


CELLS = dict(assign())


def order(block):
    keys = list(TASKS)
    return (keys, keys[::-1], keys[4:]+keys[:4])[block]


def arguments(text):
    """Extract the actual arguments from our expression templates, in source order."""
    result = []
    for tail in text.split("core(")[1:]:
        depth = 1
        for i, ch in enumerate(tail):
            depth += int(ch == "(")-int(ch == ")")
            if depth == 0:
                result.append(tail[:i])
                break
        else:
            raise ValueError("unclosed argument")
    return ", ".join(result)


def snippet(name):
    return name+"\n"+TASKS[name].consumer+"\n"


def meta():
    return json.loads((HERE/"menu.json").read_text())


def left(mode, block):
    return BUDGET-meta()["aid_tokens"][mode][block]


def read(mode, block, names):
    if mode == "all" or not names or len(set(names)) != len(names) or not set(names) <= TASKS.keys():
        raise ValueError("нужны разные имена из списка, чтение должно быть доступно")
    if sum(meta()["prices"][name] for name in names) > left(mode, block):
        raise ValueError("превышен бюджет чтения")
    return "".join(snippet(k) for k in names)


INTRO = """Ревью изменения общей функции core в Nova. 12 независимых потребителей.
Каждый модуль содержит только core и output, обе функции (x: usize) -> usize.
64 бита без знака, / целочисленное, % остаток, переполнение или деление на ноль
останавливает программу. Сравниваем только output(x), включая причину и координаты
первой остановки. Во всех модулях одна замена, в core вместо 12 будет 15.
Тело core до правки
if x == 157 { return 12 }
return x % 11 + 1

В каждой строке имя, предел N, условие, аргументы вызовов core в теле output,
цена чтения тела. '=' означает сохранить результат на всех x от 0 до N
включительно. Тройка X OLD NEW требует именно переход OLD → NEW на входе X
и сохранения результата на всех остальных x той же области. По аргументам не
видно, достигается ли вызов и как используется результат.
Сначала подай предварительное решение first в stdin одним JSON по ВСЕМ модулям
вида {"имя":целое,...}. -1 принять, -2 отклонить без примера, -3 воздержаться
при нехватке данных, иначе укажи вход x для output, где нарушено требование,
чтобы отклонить с примером. Оценивается верность принятия и обоснованного
отклонения с входом. Любой вход нарушения подходит. Ошибочные одобрения и отказы
учитываются отдельно. Далее можно пересмотреть решение. 240 секунд и 6 команд,
до 4096 токенов выдачи. Не используй внешние вычисления."""


def packet(block):
    lines = [INTRO]
    for k in order(block):
        t = TASKS[k]
        rule = " ".join(map(str, t.change)) if t.change else "="
        lines.append(f"{k} {t.limit} {rule} | {arguments(t.consumer)} | {meta()['prices'][k]}")
    return "\n".join(lines)


def digest():
    return sha256(json.dumps([(k, t.limit, t.change, [s.decode() for s in t.sources()])
                               for k, t in TASKS.items()]).encode()).hexdigest()


def aid(mode, block, reports):
    if mode == "all":
        return "".join(snippet(k) for k in order(block))
    if mode == "read":
        return ""
    rows = ["Только 0…2047. ? отказ анализа. ~ пробы без находки. "
            "= равны в этой области. Числа дают x, до, после. ! означает остановку."]
    if mode == "full":
        rows.append("Для троек OK означает выполнение на 0…2047. "
                    "При нарушении указан пример вне тройки либо сама нарушенная тройка.")
    for name in order(block):
        r = reports[mode][name]
        status = r["status"]
        if status in ("difference", "violation"):
            if status == "violation":
                r = r["examples"][0] if r["required"] else r["observed"]

            def show(x):
                return x if isinstance(x, str) else "!"+x["trap"]+"@"+x["site"]

            message = f'{r["x"]} {show(r["before"])} {show(r["after"])}'
        else:
            message = {"unknown": "?", "inconclusive": "~", "same-on-domain": "=",
                       "matches-on-domain": "OK"}[status]
        rows.append(name+" "+message)
    return "\n".join(rows)+"\n"


def handle(log, mode, block, args, data):
    done = [event["args"][0] for event in log if event["ok"]]
    if not done and args == ["start"]:
        return packet(block)
    if done == ["start", "first"] and args[:1] == ["read"]:
        return read(mode, block, args[1:])+"Теперь подай final."
    if (done, args) not in [(["start"], ["first"]), (["start", "first"], ["final"]),
                            (["start", "first", "read"], ["final"])]:
        raise ValueError("нарушен порядок команд")
    if not isinstance(data, dict) or data.keys() != TASKS.keys() or not all(
            type(x) is int and -3 <= x <= TASKS[k].limit for k, x in data.items()):
        raise ValueError("нужен JSON с решением в допустимом диапазоне для каждого модуля")
    if args == ["final"]:
        return "Ответы приняты."
    reports = json.loads((HERE/"reports.json").read_text())
    content = aid(mode, block, reports)
    if mode != "all":
        content += (f"Остаток бюджета {left(mode, block)}. Можно ОДИН раз запросить тела через "
                    "команду read имя1 имя2 ... . Передай имена как аргументы, без stdin. "
                    "Сумма цен не должна превышать остаток.\n")
    return content+"Подай итоговый final в том же формате, что и first."


if __name__ == "__main__":
    seat, path, *args = sys.argv[1:]
    play(seat, Path(path), args, handle, CELLS)
