"""Frozen two-version tasks. No tests or solutions are exposed by the terminal."""
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from random import Random
import ast
import re
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import control
import reader
import runpacks
from drafts import PROGRAM, correct, state

FORMS = {
    "full":"Сначала старый файл a, затем новый b, оба целиком.",
    "rcs":"Старый a и GNU diff -n. dN K удаляет K строк с N-й, aN K добавляет следующие K строк после N-й. Номера старой версии с 1.",
    "unified":"Старый a и GNU diff -u. Строки с минусом удалить, с плюсом добавить, с пробелом оставить.",
    "align":"Версии a (старая) и b (новая) после списка имён и размеров. Для каждого файла читайте его блоки по порядку.",
}
RULES = """Верни в новую версию Nova расчёт результата mix из старой. В новой изменены привязка аргументов при вызове и модуль. Сохрани обе эти правки и весь остальной код. Восстанови зависимость от тех же величин шага, что и раньше, с новым m.
Измени только выражение после return в mix. Разрешены u, v, w, числа 1…11, +, *, скобки и итоговое %m для всего выражения. До 64 символов, без слова return.
Команды old и new по желанию дают полный текст одной версии. Сдай first 'выражение'. Ответ — только проверка компилятора, 0 означает допуск. Сдай final same либо final 'выражение'. После записи следующая задача по card."""
COMMAND = "python3 -BS nova/compiler/trials/readpacks/edit/play.py work/edits_28197"
INTRO = """Вы независимый участник эксперимента программирования. Выполните обе задачи сейчас. Работайте только через команду {cmd} card с помощью functions.exec и tools.exec_command. Полный текст output читайте через text. Затем в той же команде заменяйте card только действием из карточки. Каждая команда отдельно, последовательно. Запрещены просмотр файлов, кода терминала, ответов других участников, иные команды, инструменты и обработка скриптами. После первого «записано» вызовите card для следующей задачи. После второго «записано» ответьте только «готово»."""
SEED = 28197
MARK = "(u+v+w*11)%m"
ORDERS = list(permutations(("old","x","cur")))
NAMES = "uvw"


def schedule():
    roles = [(block,"RE" if block%2 else "ER",form) for block in range(4) for form in FORMS]
    Random(SEED).shuffle(roles)
    return {f"s{k:02d}":role for k,role in enumerate(roles)}


def role(block,task):
    offset = block*2+(task=="R")
    index = (6,2,1,7,3,5,4,0)[offset]
    before = ORDERS[(3*offset+block)%6]
    # Chronological shifts (11, 12, 22, 21). Balanced separately for ER and RE.
    shift = ((1,1),(2,1),(2,2),(1,2))[block][task=="R"]
    return index,before,before[shift:]+before[:shift]


def expression(task,k,order):
    env = dict(zip(order,NAMES,strict=True))
    a,b,c = (env[v] for v in ("old","x","cur"))
    return f"({a}+{c}*{k})%m" if task=="E" else f"({a}*{k}+{b}+{c})%m"


def source(task,j,order,expr,old):
    state_name = state(task,j)
    args = ",".join(order)
    block = [f"let old={state_name}[0]", "let p=dst[i-1]",
             f"let x=step{j}(&mut {state_name},old,xs[i],p,m)",
             f"let cur={state_name}[0]",f"i=put{j}(&mut dst,i,mix{j}({args},m))"]
    text = PROGRAM.split("\n",1)[1].format(
        j=j,s=state_name,result="x",prefix="edge" if task=="E" else "run",
        args="",sum=MARK,block="\n        ".join(block))
    text = text.replace("cur:usize, m:usize","u:usize, v:usize, w:usize, m:usize")
    text = text.replace(f"({MARK})%m",expr)
    if old:
        text = text.replace("limit%65519","limit%65518")
    return text


def versions(block,task):
    j,old,new = role(block,task)
    return (source(task,j,old,expression(task,j+2,old),True),
            source(task,j,new,MARK,False))


def patch(block,task,expr):
    if len(expr)>64 or not re.fullmatch(r"[uvw0-9+*() ]+% *m *",expr):
        raise ValueError("формат")
    numbers = re.findall("[0-9]+",expr)
    if any(v not in {str(n) for n in range(1,12)} for v in numbers):
        raise ValueError("число")
    try:
        tree = ast.parse(expr.strip(), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("формат") from exc
    if not (isinstance(tree,ast.BinOp) and isinstance(tree.op,ast.Mod)
            and isinstance(tree.right,ast.Name) and tree.right.id=="m"
            and all(type(node) in (ast.Name,ast.BinOp,ast.Add,ast.Mult,ast.Load,ast.Constant)
                    for node in ast.walk(tree.left))):
        raise ValueError("арифметика")
    text = versions(block,task)[1]
    assert text.count(MARK)==1
    return text.replace(MARK,expr)


def rcs(before,after):
    with TemporaryDirectory() as work:
        for name,data in (("a",before),("b",after)):
            (Path(work)/name).write_bytes(data)
        p = sp.run(["diff","-n","--","a","b"],cwd=work,capture_output=True,env={"LC_ALL":"C"})
        assert p.returncode==1 and not p.stderr
    parts = before.splitlines(keepends=True)
    ops = iter(p.stdout.splitlines(keepends=True))
    shift = 0
    for cmd in ops:
        operation,n,k = re.fullmatch(rb"([ad])(\d+) (\d+)\n",cmd).groups()
        i,count = int(n)+shift,int(k)
        if operation==b"d":
            assert i>=1 and i+count-1<=len(parts)
            del parts[i-1:i-1+count]
            shift-=count
        else:
            assert 0<=i<=len(parts)
            parts[i:i]=[next(ops) for _ in range(count)]
            shift+=count
    assert b"".join(parts)==after
    return p.stdout


def card(block,task,form):
    a,b = [text.encode() for text in versions(block,task)]
    pair = [("a.nova",a),("b.nova",b)]
    if form=="full":
        packet = b"=== a.nova ===\n"+a+b"=== b.nova ===\n"+b
    elif form=="align":
        packet = reader.encode(pair,align=True)
        assert reader.decode(packet)==pair
    elif form=="rcs":
        packet = a+b"=== diff -n ===\n"+rcs(a,b)
    else:
        assert form=="unified"
        packet = a+b"=== diff -u ===\n"+control.control(pair)[1][1]
    return RULES+"\n"+FORMS[form]+"\n"+packet.decode()


def digest(text):
    return sha256(text.encode()).hexdigest()
