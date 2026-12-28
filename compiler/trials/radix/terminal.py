"""Line edits and actual CLI diagnostics. The control removes only locations."""
from argparse import ArgumentParser, REMAINDER
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from cases import ROOT, TASKS, assignments, draft, read_log, render, template
from contract import DONE, TEXT, DIGITS, event

sys.path.insert(0,str(ROOT.parents[1]))
import ir01

CLI = Path(ir01.__file__).resolve().with_name("nova01.py")
DENIED = "команда недоступна на этом шаге"
ERROR = "ошибка формы "


def inspect(text):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"module.nova"
        path.write_text(text)
        p = sp.run([sys.executable,"-BS",CLI,"--library","--inspect","--opt-ir","--ir-digits",path],
                   capture_output=True,timeout=10)
        assert not p.returncode and not p.stderr, (p.returncode,p.stderr[:200])
        return json.loads(p.stdout)["work"]["ir"]["digits"]


def view(decision, positions):
    data = dict(decision)
    if "operands" in data and not positions:
        data["operands"] = [value for _,value in data["operands"]]
    return json.dumps(data,separators=(",",":"),ensure_ascii=False)


def card(task, diagnostic):
    return "\n".join([TEXT[task],DIGITS,
        "Исправь work после неполной миграции. count — число событий, h1,l1 и при наличии h2,l2 — "
        "старшие и младшие разряды в порядке сумм. Проверка i32 после каждого сложения. "
        "Нужны верный ответ и быстрый путь --ir-digits. Все основания в коде пиши "
        "десятичными литералами без ведущих нулей. Диагностика показывает первую неподходящую "
        "группу, null означает выражение. Допустимая программа тоже может быть медленной.",
        "read весь файл с номерами, read N M строки от N до M включительно, find слово "
        "ищет подстроку. До 12 таких команд. Разрешены изменения знака сравнения "
        "в if, оснований после / и %, источников младших полей при возврате.",
        "До 8 замен. Сдай first 'строка:старое:новое|строка:старое:новое'. "
        "Вместо номера разрешена * для уникального выражения среди мест замен. "
        "Замени основание целиком, скобки входят в выражение. После first доступен "
        "исправленный снимок. Сдай final same либо весь патч заново к исходнику через "
        "final '...'. Дальше card для второй задачи.",
        diagnostic])


def compact(text):
    return text.replace(" ","")


def patch(task,pair,code):
    if not code or len(code)>640 or len(code.split("|"))>8 or "\n" in code or "\r" in code:
        raise ValueError("ожидается от 1 до 8 замен")
    lines, slots = template(task,pair)
    changes = {}
    for item in code.split("|"):
        fields = [s.strip() for s in item.split(":")]
        if len(fields)!=3:
            raise ValueError("ожидается строка:старое:новое")
        key, before, after = fields
        matches = [s for s in slots if key in (str(s.line),"*") and compact(s.atom)==compact(before)]
        if len(matches)!=1:
            raise ValueError("нет единственного совпадения")
        slot, = matches
        if slot.line in changes:
            raise ValueError("повтор позиции")
        values = [s for s in slot.valid if compact(s)==compact(after)]
        if len(values)!=1 or values[0]==slot.atom:
            raise ValueError("неподходящая замена или нет изменения")
        changes[slot.line] = values[0]
    return render(lines,slots,changes)


def allowed(log,args):
    if not args:
        return False
    if not any(r["args"]==["card"] and r["text"]!=DENIED for r in log):
        return args==["card"]
    op, *rest = args
    if op in ("find","read"):
        if sum(r["args"][0] in ("find","read") for r in log)>=12:
            return False
        return (op=="read" and (not rest or len(rest)==2 and all(
                    k.isascii() and k.isdigit() and len(k)<=4 for k in rest))
                or op=="find" and len(rest)==1 and 0<len(rest[0])<=72 and rest[0].isprintable())
    submitted = any(r["args"][0]=="first" and r["text"]!=DENIED for r in log)
    return len(rest)==1 and op==("final" if submitted else "first")


def snapshot(task,pair,log):
    for r in log:
        if r["args"][0]=="first" and r["text"]!=DENIED:
            try:
                return patch(task,pair,r["args"][1])
            except ValueError:
                break
    return draft(task,pair)


def response(task,setup,log,args,query=inspect):
    if not allowed(log,args):
        return DENIED
    op, *rest = args
    pair = setup["pair"]
    if op=="final":
        return DONE
    if op=="card":
        diagnostic = view(query(draft(task,pair)),setup["positions"])
        return card(task,diagnostic)
    if op=="first":
        try:
            code = patch(task,pair,rest[0])
        except ValueError as exc:
            return ERROR + str(exc)
        return view(query(code),setup["positions"])
    lines = snapshot(task,pair,log).splitlines()
    lo,hi = (map(int,rest) if op=="read" and rest else (1,len(lines)))
    if not (1<=lo<=hi):
        return DENIED
    return "\n".join(f"{n} {s}" for n,s in enumerate(lines,1)
                     if lo<=n<=hi and (op!="find" or rest[0] in s)) or "нет строк"


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("seat",choices=assignments(True))
    p.add_argument("args",nargs=REMAINDER)
    opts = p.parse_args()
    path = opts.folder/(opts.seat+".jsonl")
    setup = assignments(True)[opts.seat]
    i = sum(r["text"]==DONE for r in read_log(path))
    if not __debug__ or not opts.args or i>=2:
        p.error("unexpected request")
    task = setup["order"][i]
    event(path,task,opts.args,lambda rows: response(task,setup,[r for r in rows if r["task"]==task],
                                                   opts.args))
