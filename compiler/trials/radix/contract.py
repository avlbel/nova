"""One independent transcription of each plain-language request, before the repairs."""
from argparse import ArgumentParser, REMAINDER
import json
from pathlib import Path
import time

from cases import TASKS, read_log

EXAMPLES = {
    "S":[[(7,11),(7,524289),(8,-3)], [(1,524287),(2,2),(3,-3),(4,7)]],
    "T":[[(0,1,262145,-524290),(2,3,7,30)], [(1,3,4,5),(3,5,-2,7),(4,6,9,10)]],
}
TEXT = {
    "S": "Закрытые кассовые смены. Запись (shift,net). При смене номера смены на следующей строке "
         "прибавлять net текущей строки. Последняя смена открыта. Требуется число завершений "
         "и одна пара разрядов чистой суммы с 19 младшими битами.",
    "T": "Простои между рейсами. Запись (start,end,fuel,pay). Простой есть, если конец текущего рейса "
         "строго раньше начала следующего. Учитывать fuel и pay текущего рейса. Требуется число "
         "простоев, пара топлива с 18 младшими битами и пара оплаты с 19 младшими битами.",
}
DIGITS = ("Для каждой суммы старт с (0,0). На событии разложить очередное слагаемое на частное "
          "с усечением к нулю и знаковый остаток по основанию 2 в степени числа младших битов. "
          "Прибавить их к старшему и младшему разрядам. Затем тем же правилом перенести полные "
          "единицы основания из младшего в старший. Возвращать оба разряда в этом порядке.")
EXPECTED = {
    "S":"shift != shift net 524288|1 1 1|3 1 -2",
    "T":"end < start fuel 262144 pay 524288|1 1 1 -1 -2|0 0 0 0 0",
}
DONE = "записано"


def card(task):
    return "\n".join([TEXT[task],DIGITS,
        "Оформите договор для программирующего агента. Дайте один аргумент для "
        "submit 'поле_текущей знак поле_следующей поле_суммы основание [ещё_поле основание]|"
        "число старший младший [старший младший]|ответ на второй пример'. "
        "Используйте <,>,== или !=, десятичные числа. Два примера по порядку.",
        *[str(t) for t in EXAMPLES[task]]])


def response(task,log,args):
    if not log and args==["card"]:
        return card(task)
    if log and args[0]=="submit" and len(args)==2:
        if args[1]==EXPECTED[task]:
            return DONE
        return "Ответ не совпал, осталась одна попытка." if len(log)==1 else "попытки закончились"
    raise ValueError("unexpected command")


def event(path,task,args,handler):
    start = time.time_ns()
    rows = read_log(path)
    text = handler(rows)
    row = dict(task=task, args=args, text=text, start_ns=start, end_ns=time.time_ns())
    path.parent.mkdir(exist_ok=True)
    with path.open("a") as out:
        print(json.dumps(row,ensure_ascii=False),file=out)
    print(text)


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("task",choices=TASKS)
    p.add_argument("args",nargs=REMAINDER)
    opts = p.parse_args()
    path = opts.folder/(opts.task+".jsonl")
    log = read_log(path)
    if not __debug__ or not opts.args or len(log) >= 3 or (log and log[-1]["text"]==DONE):
        p.error("unexpected request")
    event(path,opts.task,opts.args,lambda rows: response(opts.task,rows,opts.args))
