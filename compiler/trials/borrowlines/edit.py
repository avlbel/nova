"""One session for two library bundles. No hidden observations at submission."""
import argparse
import json
from pathlib import Path
import re

from common import NAMES, checked_kit, batch, event, read_log, DENIED, DONE
from drafts import assignments, blocks, complete, expression, state
from prepare import ANSWER

LEX = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[][&(),=\-]")


def tokens(text):
    result = LEX.findall(text)
    if not result or "".join(result) != text.replace(" ", ""):
        raise ValueError("символ в выражении")
    return result


def extraction(task, j, lines):
    """Inlining every binding must restore the exact original token sequence.

    This syntactic check cannot detect a read which crossed a write.
    Restrict RHS to whole reads or calls. Only a read may be reused.
    """
    s = state(task, j)
    original = tokens(expression(task, j))
    names = set(original) | {"let", "var", "limit", "while", "return", "if", "else", "fn"}
    reads = [tokens(t) for t in (s+"[0]", "xs[i]", "dst[i-1]")]
    calls = (f"step{j}", f"mix{j}")
    bindings = []
    if not 2 <= len(lines) <= 7:
        raise ValueError("от 1 до 6 let и присваивание i")
    for line in lines[:-1]:
        fields = tokens(line)
        if (len(fields)<4 or fields[0]!="let" or fields[2]!="=" or
                not re.fullmatch("[a-z][a-z0-9_]{0,15}", fields[1]) or fields[1] in names):
            raise ValueError("ожидается let со свежим именем")
        name, value = fields[1], fields[3:]
        if value not in reads:
            if value[0] not in calls or value[1:2]!=["("] or value[-1]!=")":
                raise ValueError("выноси полное чтение или вызов")
            depth = 1
            for token in value[2:-1]:
                depth += (token=="(")-(token==")")
                if depth < 1:
                    raise ValueError("незавершённый вызов")
            if depth!=1:
                raise ValueError("скобки")
        names.add(name)
        bindings.append((name, value))
    body = tokens(lines[-1])
    for name, value in reversed(bindings):
        count = body.count(name)
        if not count or count>1 and value not in reads:
            raise ValueError("неиспользуемое имя или повтор вызова")
        if len(body)+(len(value)-1)*count > len(original):
            raise ValueError("лишние операции")
        body = [t for word in body for t in (value if word==name else [word])]
    if body != original:
        raise ValueError("подстановка let не вернула исходное выражение")


def patch(task, order, code):
    data = blocks(task)
    if len(code)>2000 or not code.isascii() or not code.isprintable():
        raise ValueError("длина или символ")
    changed = set()
    for part in code.split(";"):
        key, mark, body = part.strip().partition(":")
        if not mark or key not in tuple(NAMES) or key in changed:
            raise ValueError("имя файла или повтор")
        j = order[NAMES.index(key)]
        if len(data[j])!=1:
            raise ValueError("нет отказа в файле "+key)
        lines = [s.strip() for s in body.split("|")]
        extraction(task, j, lines)
        changed.add(key)
        data[j] = lines
    return data


def snippet(text, diagnostic):
    """Use byte offsets against the same snapshot. Cross-check scalar coordinates."""
    site = json.loads(diagnostic)
    loc, span = site["pos"], site["span"]
    if loc in (None, "EOF") or span is None:
        return None
    data = text.encode("utf-8")
    a,b = span
    if not 0 <= a < b <= len(data):
        raise ValueError("span")
    data[a:b].decode("utf-8")
    before = data[:a]
    line = 1+before.count(b"\n")
    start = before.rfind(b"\n")+1
    column = 1+len(before[start:].decode("utf-8"))
    if f"{line}:{column}" != loc:
        raise ValueError("pos")
    return data[start:].split(b"\n",1)[0].removesuffix(b"\r").decode("utf-8")


def display(kit, task, setup, data):
    programs = complete(task, data)
    texts = [programs[i] for i in setup["keys"][task]]
    rows = []
    for key, text, reply in zip(NAMES, texts, batch(kit, texts), strict=True):
        rows.append(key+" "+reply)
        if setup["excerpt"] and reply!="0":
            line = snippet(text, reply)
            if line is not None:
                rows.append(line)
    return "\n".join(rows)


def card(task):
    m, first, update, output = ANSWER[task].split(";")
    return "\n".join((
        "Исправь пересечения заёмов в отклонённых библиотеках Nova. Успешные файлы верны. "
        "Все числа usize. Вычислять слева направо. Передача &mut запрещает и другое "
        "чтение объекта до конца вызова. Вложенный вызов освобождает заём при возврате.",
        f"m={m}. При наличии места первый выход {first}, состояние 0. На шагах с i=1 "
        f"old прежнее состояние, x=xs[i]%m, p=dst[i-1]. step обновляет состояние s={update}, "
        f"mix вычисляет {output} (k задан в файле), put пишет dst[i] и возвращает i+1. "
        "Сохрани порядок эффектов и значения чтений относительно обновления.",
        "Выдан check-series по a…h, 0 успех. read a b ... показывает файлы, до 12 запросов. "
        "Замени оператор i=put... в каждом отклонённом файле. Можно лишь вынести от 1 до 6 "
        "чтений элемента или целых вызовов step и mix в let. Подстановка let должна вернуть "
        "исходное выражение. Имена свежие, [a-z][a-z0-9_]{0,15}.",
        "Сдай first 'a:let имя=...|let имя=...|i=put...;b:let имя=...|i=put...'. "
        "После ответа на first можно читать новый снимок. Сдай final same либо final '...' "
        "со всем патчем к исходному черновику. Затем новая card для второй задачи."))


def phase(log, args):
    if not log:
        return "card" if args==["card"] else "deny"
    op, *keys = args
    if op=="read":
        if (not keys or any(k not in tuple(NAMES) for k in keys) or len(set(keys))!=len(keys)
                or sum(r["args"][0]=="read" for r in log)>=12):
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
    return blocks(task)


def response(kit, task, setup, log, args):
    op = phase(log, args)
    order = setup["keys"][task]
    if op=="card":
        return card(task)+"\n"+display(kit, task, setup, blocks(task))
    if op=="deny":
        return DENIED
    if op=="final":
        return DONE
    if op=="first":
        try:
            updated = patch(task, order, args[1])
        except ValueError as exc:
            return "ошибка формы "+str(exc)
        return display(kit, task, setup, updated)
    programs = complete(task, snapshot(task, order, log))
    return "\n".join(k+"\n"+programs[order[NAMES.index(k)]] for k in args[1:])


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
