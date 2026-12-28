# Может ли обновление потерять перестановку аргументов

[План](EDIT_PLAN.md) 2bf235b2 после [примера одинаковой длины](../TRIPLES.md).
Проверка восьми ранее зафиксированных задач. Сессии с новыми
участниками пока не проводились.

## Повторение

Из compiler/trials/readpacks/edit. В переменной KIT полный путь
к доверенному комплекту owner GCC с check-series, указанному в
[предыдущем опыте](../edit/README.md). Нужны и обычные зависимости
[проверки](../edit/preflight.py) и библиотеки санитайзеров.

```bash
python3 -BS - <<'PY'
import os
from pathlib import Path
from assignment import role, versions, expression, source, patch, MARK, rcs
from preflight import JUDGE, verify, frozen, runpacks
from rcs_packet import _restore
from seen import digest, reply, decode

assert __debug__
kit = Path(os.environ["KIT"]).resolve(strict=True)
expected = verify()
assert runpacks.native.checked_kit(kit) == frozen()["kit"]
for block in range(4):
    for task in "ER":
        key = f"{block}-{task}"
        i, before, after = role(block,task)
        a,c = [s.encode() for s in versions(block,task)]
        prior = expression(task,i+2,before)
        b = source(task,i,after,prior,True).encode()
        assert a != b and len(a)==len(b) and b!=c
        script = rcs(b,c)
        wrong = _restore(a,script,len(c))
        assert wrong == source(task,i,before,MARK,False).encode()
        lines = [(x,y) for x,y in zip(c.splitlines(),wrong.splitlines(),strict=True) if x!=y]
        assert len(lines)==1 and all(f"mix{i}(".encode() in x for x in lines[0])
        assert reply(digest(b),b,c).startswith(b"RCS ")
        full = reply(digest(a),b,c)
        assert full.startswith(b"STALE ") and decode(full,a,digest(a))==c
        for label,expr,status in [("copied",prior,"wrong"),
                                  ("target",expression(task,i+2,after),"ok")]:
            text = patch(block,task,expr)
            result = JUDGE.grade(kit,task,i,text)
            assert result["status"]==status
            assert result["index"]==expected[key][label]
            assert JUDGE.grade(kit,task,i,text,True)==result
            print(key,label,len(a),len(c),status,result["index"],flush=True)
PY
```

## Результат

Во всех [восьми задачах](edit-control.txt) A и B одинаковой длины.
У получателя, применившего команды B→C к A, получился текст в точности
размера C. Отличалась только строка вызова mix. Сверка отпечатка
при совпадении вернула RCS, при утрате версии — полный STALE
со всеми байтами C. В таблице каждая строка содержит номер группы
и задачу, контроль, размеры A и C, статус и число пройденных примеров.

Если вставить прежнюю формулу от A в настоящий C, она проходит
проверку компилятора, но ошибается уже на первом примере. Это произошло
8 раз из 8. С учётом новой привязки аргументов все восемь выражений
прошли по 8938 примеров. Совпали результаты B4 и штатного компилятора
в обычной сборке GCC и при повторении через GCC с ASan и UBSan.
Проверялись две смоделированные правки. Участники могли бы запросить
полный файл или заметить перестановку по другим признакам. Долю
ошибок агента из этого контроля получить нельзя.

Следующий шаг — подготовить и закрепить новые задачи с обеими
привязками по [плану](EDIT_PLAN.md), затем измерить стоимость
успешной правки с обоими порогами относительно C.
