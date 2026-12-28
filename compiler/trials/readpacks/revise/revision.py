"""Balanced update tasks using the existing restricted arithmetic and the #368 oracle."""
from functools import lru_cache
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"edit"))
import assignment as prior
from assignment import correct, expression, reader, runpacks, source, MARK
import rcs_packet as rcs
import seen

SEED = 28221
FORMS = ("full", "diff", "seen")
BLOCKS = range(8)
COMMAND = "python3 -BS nova/compiler/trials/readpacks/revise/task_cli.py work/r28221"
PROMPT = ("Вы независимый участник эксперимента программирования. Выполните обе задачи только через "
          "команду {cmd} card с помощью functions.exec и tools.exec_command. Читайте весь output через text. "
          "Затем заменяйте card только действием из задания. Каждый вызов отдельно. Другие команды, инструменты, "
          "просмотр файлов и обработка скриптами запрещены. После первого «записано» вызовите card для следующей "
          "задачи. После второго «записано» ответьте только «готово».")
INTRO = """Сохраните старый текст A библиотеки Nova в контексте. Затем запросите обновление. По пути старого файла на диске уже может оказаться промежуточный текст B. Цель правки — последний текст C."""
GUIDE = {
    "full":"Вызовите update, получите весь C.",
    "diff":"Вызовите update, получите команды GNU diff -n от текста B на диске к C, без сверки с A.",
    "seen":"Вызовите update и через пробел укажите полный отпечаток A после размера в SNAP. RCS передаёт правку. STALE или FULL содержит весь C."
}
TASK = """Верните в C формулу mix из A. Сохраните зависимость от тех же величин шага при новом m. Вызов mix в C мог сохранить или изменить порядок аргументов. Весь остальной код C останется как есть.
Сдайте только выражение после return в mix. Разрешены u, v, w, числа 1…11, +, *, скобки и итоговое %m для всего выражения. До 64 символов, без return. Команды old и new по желанию дают полный текст A и C соответственно.
Вызовите first 'выражение'. Ответ — только проверка компилятора, 0 означает допуск. Затем final same либо final 'выражение'. Отказавшую команду можно повторить."""


def factors(block,task):
    x,y,z = block>>2,(block>>1)&1,block&1
    return (x,y) if task=="E" else (y^z,x^y^z)


def schedule():
    roles = [(block,"RE" if block%2 else "ER",form) for block in BLOCKS for form in FORMS]
    Random(SEED).shuffle(roles)
    return {f"s{i:02d}":role for i,role in enumerate(roles)}


def role(block,task):
    rng = Random(SEED+100+ord(task))
    index = rng.sample(list(BLOCKS),8)[block]
    before = rng.choices(prior.ORDERS,k=8)[block]
    stale,changed = factors(block,task)
    shift = (1+((block%2)^stale)) if changed else 0
    return index,before,before[shift:]+before[:shift]


@lru_cache(maxsize=16)
def versions(block,task):
    i,before,after = role(block,task)
    formula = expression(task,i+2,before)
    a = source(task,i,before,formula,True)
    stale,_ = factors(block,task)
    b = source(task,i,after,formula,True).replace("limit%65518","limit%65517") if stale else a
    c = source(task,i,after,MARK,False)
    return a,b,c


def patch(block,task,expr):
    # Reuse the frozen grammar, never the older task's resulting program.
    prior.patch(0,task,expr)
    target = versions(block,task)[2]
    assert target.count(MARK)==1
    return target.replace(MARK,expr)


def card(block,task,form):
    a = versions(block,task)[0].encode()
    left = seen.snapshot(a) if form=="seen" else a
    return "\n".join((INTRO,GUIDE[form],"",left.decode()))


def update(block,task,form,token):
    _,b,c = (s.encode() for s in versions(block,task))
    if form=="seen":
        answer = seen.reply(token,b,c)
    elif form=="diff":
        answer = rcs.NOTE+rcs._diff(b,c)
    else:
        assert form=="full"
        answer = c
    return TASK+"\n\n"+answer.decode()
