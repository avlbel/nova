"""Freeze three reading methods, two files, and two states of each base."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import shutil
import sys

from ask import instruction

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"context"))
from cards import TASKS
from history import _git
from rcs_packet import NOTE
from rcs_price import diff
import seen


FORMS = ("full","diff","seen")
INTRO = """Вам нужен контекст правки в НОВОЙ версии одного файла Nova. Ниже сначала старая версия. После неё запросите обновление. Старый файл на диске мог измениться. При необходимости после обновления аргумент again один раз выдаст полный новый файл. Отказавшую команду можно повторить."""
GOAL = """Для каждого из ДВУХ префиксов ниже найдите в НОВОМ тексте строку, начинающуюся после отступа с этого префикса. Выпишите две непосредственно предыдущие строки и саму найденную строку в исходном порядке. Уберите только отступы и конечные пробелы. Пустая строка считается.
Ответ одним JSON-массивом из шести строк, по три на префикс в указанном порядке, без пояснений и разметки."""


def seats():
    order = [(task,stale,form) for task in TASKS for stale in (False,True) for form in FORMS]
    Random(28211).shuffle(order)
    return {f"p{i:02d}":row for i,row in enumerate(order)}


def texts():
    with (ROOT/"aligned.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for task,(idx,targets) in TASKS.items():
        row = rows[idx]
        name = json.loads(row["paths"])[0][4:]
        old,new = [_git("show",row[k]+":"+name) for k in ("base","episode")]
        assert [sha256(s).hexdigest() for s in (old,new)]==row["blobs"].split()
        lines = new.decode().split("\n")
        expected = []
        for target in targets:
            assert target not in old.decode()
            pos, = [i for i,line in enumerate(lines) if line.lstrip().startswith(target)]
            assert pos >= 2
            expected.extend(line.strip() for line in lines[pos-2:pos+1])
        yield task,old,new,expected


def generate():
    data = {t:(a,b,out) for t,a,b,out in texts()}
    cards = {}
    for key,(task,stale,form) in seats().items():
        old,new,_ = data[task]
        base = new if stale else old
        action = ["update"]
        request = "Для обновления вызовите с аргументом update."
        first = old
        if form=="full":
            update = new
            request += " Получите полный новый текст."
        elif form=="diff":
            update = NOTE+diff(base,new)
            request += " Получите команды diff -n между файлами на диске, без сверки версий."
        else:
            request = ("Для обновления вызовите с аргументами update и полным отпечатком "
                       "из заголовка SNAP (после размера). Ответ RCS содержит правку. "
                       "FULL и STALE содержат полный новый текст.")
            first = seen.snapshot(old)
            action.append(seen.digest(old))
            update = seen.reply(action[1],base,new)
            assert seen.decode(update,old,action[1])==new
            assert update.startswith(b"STALE " if stale else b"RCS ")
        cards[key] = dict(old="\n".join((INTRO,request,"",first.decode())),action=action,
                          update="\n".join((GOAL,*TASKS[task][1],"",update.decode())),
                          again=new.decode())
    return cards,{task:out for task,(_,_,out) in data.items()}


def seal(cards):
    return {name:sha256(json.dumps([instruction(name),card],ensure_ascii=False).encode()).hexdigest()
            for name,card in cards.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    cards,_ = generate()
    hashes = seal(cards)
    path = HERE/"cards.json"
    if args.new:
        args.new.mkdir()
        (args.new/"logs").mkdir()
        shutil.copyfile(HERE/"ask.py",args.new/"ask.py")
        with (args.new/"test.json").open("x") as stream:
            json.dump(cards,stream,ensure_ascii=False)
        with path.open("x") as stream:
            json.dump(hashes,stream,indent=2)
            stream.write("\n")
    assert hashes==json.loads(path.read_text())
    print("verified",len(hashes),"cards")
    print(instruction("p00"))


if __name__=="__main__":
    main()
