"""One accepted change is a list of replacements to the original draft."""
import argparse
import json
from pathlib import Path
import re
import subprocess as sp
import tempfile

from cases import (NAMES, DESCRIPTIONS, RULES, BOUND, assignments, draft, render, checked_kit,
                   read_log, event)

DENIED = "команда недоступна на этом шаге"
DONE = "записано"


def card(task, setup):
    order = setup["keys"][task]
    bad = NAMES[order.index(5)]
    family = (f"Переход между соседними словами. На событии записать индекс с единицы, "
              f"иначе 0. В начале 0. Файл {bad} для [2,1] при limit=2 и длине dst 2 "
              "даёт [0,0] вместо [0,2]." if task=="E" else
              f"Записать в каждой позиции длину текущей непрерывной серии подходящих слов, "
              f"включая текущее. При нарушении 0. Файл {bad} падает на [3,0] при длине dst 1.")
    protocol = ("Команда check all проверяет 8 файлов сразу. При статусе 0 читай каждую строку по порядку, "
                "0 успех, объект отказ. " if setup["series"] else "")
    return "\n".join([
        "Исправь восемь независимых библиотек Nova после переименований. Обрабатывать первые "
        "min(xs.len,dst.len) слов слева направо, вернуть это число. Хвост и xs не менять. "
        "Все числа usize, неизменная переменная порога limit.",
        family+" Остальные неисправные файлы отклоняются B4. В одном файле может быть несколько ошибок.",
        *[name+" "+DESCRIPTIONS[task][i] for name,i in zip(NAMES, order)],
        "read a b ... показывает программу по именам, check a проверяет один файл. "
        +protocol+"Можно прочитать до 16 и проверить до 16 файлов с повторами.",
        "Меняй только выражения вместо меток в квадратных скобках. "
        "W проверяет границы через < и &&, P условие с именами, 0, сравнениями, && или ||. "
        "В остальных метках число 0, имя или имя + 1. До 8 замен.",
        "Сдай first 'aW=выражение;bP=выражение' по меткам прочитанного кода. "
        "После ответа доступен исправленный снимок. Сдай final same либо весь патч заново "
        "относительно исходного черновика через final '...'. Затем новая card для второй задачи."
    ])


def show(task, i, data):
    return render(task, i, {key:f"[{key}]{v}" for key,v in data[i].items()})


def allowed(task, slot, raw):
    tokens = re.findall(r"&&|\|\||<=|>=|==|!=|[a-z]+|[.<>+]|[01]", raw)
    if not raw or "".join(tokens) != raw.replace(" ",""):
        return False
    compact = "".join(tokens)
    if slot == "W":
        return compact in ("i<xs.len","i<dst.len","i<xs.len&&i<dst.len","i<dst.len&&i<xs.len")
    if slot == "P":
        # Only comparisons of in-scope words, optionally one boolean connective.
        atom = "(?:prev|cur|limit|i|0)" if task == "E" else "(?:count|cur|limit|i|0)"
        cmp = atom+"(?:<|<=|>|>=|==|!=)"+atom
        return bool(re.fullmatch(cmp+"(?:(?:&&|\\|\\|)"+cmp+")?", compact))
    names = {"cur", "i", "limit", "prev" if task == "E" else "count"}
    return compact == "0" or compact in names or compact in {s+"+1" for s in names}


def patch(task, order, code):
    data = draft(task)
    changes = code.split(";")
    if len(changes)>8 or len(code)>640 or "\n" in code or "\r" in code:
        raise ValueError("слишком много замен")
    used = set()
    for part in changes:
        name, mark, raw = part.strip().partition("=")
        key, value = name.strip(), raw.strip()
        if (not mark or len(key)!=2 or key[0] not in NAMES or key in used
                or not re.fullmatch(r"[a-z0-9. <>=!&|+]{1,72}", raw)):
            raise ValueError("формат или повтор метки")
        i, slot = order[NAMES.index(key[0])], key[1]
        if slot not in data[i] or not allowed(task, slot, value):
            raise ValueError("неизвестная метка или выражение")
        if value.replace(" ","") == data[i][slot].replace(" ",""):
            raise ValueError("нет изменения")
        data[i][slot] = value
        used.add(key)
    return data


def complete(data, task):
    return [render(task, i, s) for i,s in enumerate(data)]


def single(kit, source):
    p = sp.run([kit/"check"], input=source.encode(), capture_output=True, timeout=10)
    assert p.returncode in (0,2) and not p.stdout
    if p.returncode == 0:
        assert not p.stderr
        return "0"
    assert p.stderr.endswith(b"\n") and p.stderr.count(b"\n")==1
    assert json.loads(p.stderr)["code"]
    return p.stderr[:-1].decode()


def batch(kit, texts):
    with tempfile.TemporaryDirectory() as work:
        paths = []
        for i, source in enumerate(texts):
            path = Path(work)/str(i)
            path.write_text(source)
            paths.append(path)
        p = sp.run([kit/"check-series", *paths], capture_output=True, timeout=10)
    assert p.returncode==0 and not p.stderr
    lines = p.stdout.decode().splitlines()
    assert len(lines)==len(texts) and p.stdout == ("\n".join(lines)+"\n").encode()
    for line in lines:
        assert line=="0" or json.loads(line)["code"]
    return lines


def phase(log, args, setup):
    if not log:
        return "card" if args == ["card"] else "deny"
    if not args:
        return "deny"
    op, *keys = args
    if op in ("check","read"):
        all_files = op=="check" and keys==["all"] and setup["series"]
        if not all_files and (not keys or any(k not in tuple(NAMES) for k in keys)
                    or len(set(keys))!=len(keys) or (op=="check" and len(keys)!=1)):
            return "deny"
        used = sum(8 if r["args"][1:]==["all"] else len(r["args"])-1 for r in log
                   if r["args"][0]==op and r["text"]!=DENIED)
        if used+(8 if all_files else len(keys))>16:
            return "deny"
        return op
    first = any(r["args"][0]=="first" and r["text"]!=DENIED for r in log)
    return op if len(keys)==1 and op==("final" if first else "first") else "deny"


def snapshot(task, order, log):
    for r in log:
        if r["args"][0]=="first" and r["text"]!=DENIED:
            try:
                return patch(task, order, r["args"][1])
            except ValueError:
                break
    return draft(task)


def response(kit, task, setup, log, args):
    kind = phase(log, args, setup)
    order = setup["keys"][task]
    if kind == "card":
        return card(task, setup)
    if kind == "deny":
        return DENIED
    if kind == "final":
        return DONE
    if kind == "first":
        try:
            texts = complete(patch(task, order, args[1]), task)
        except ValueError as exc:
            return "ошибка формы "+str(exc)
        lines = batch(kit, [texts[i] for i in order])
        return f"отказов B4 {sum(s!='0' for s in lines)}"
    data = snapshot(task, order, log)
    if kind == "read":
        return "\n".join(k+"\n"+show(task, order[NAMES.index(k)], data) for k in args[1:])
    texts = complete(data, task)
    if args[1]=="all":
        return "статус 0\n"+"\n".join(batch(kit, [texts[i] for i in order]))
    line = single(kit, texts[order[NAMES.index(args[1])]])
    return "статус 0" if line=="0" else "статус 2\n"+line


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kit",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("seat",choices=assignments())
    parser.add_argument("args",nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    if not __debug__ or not opts.args:
        parser.error("keep assertions, supply command")
    checked_kit(opts.kit)
    path = opts.folder/(opts.seat+".jsonl")
    setup = assignments()[opts.seat]
    index = sum(r["text"]==DONE for r in read_log(path))
    if index>=2:
        parser.error("finished")
    task = setup["order"][index]
    event(path, task, opts.args, lambda log: response(opts.kit, task, setup,
          [r for r in log if r["task"]==task], opts.args))
