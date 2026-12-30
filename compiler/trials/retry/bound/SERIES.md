# Wallet. От разделения обработчиков к границам счётчиков

30 декабря 2026 года по UTC. Изменения касаются только
исследовательского режима. Управление памятью и правила Nova
сохранены. [Исходный опыт на правках Wallet и Queue](../README.md)
оценивал работу агентов. Эта серия проверяет выдачу C для шести
редакций Wallet. Успех отдельной нативной группы не даёт нового
зачёта агенту. Для проверки стоимости успешной правки придётся
отдельно оценить все сданные программы в принятом режиме.

## Отбор

В [частичном разделении](../stride/PREFIX.md) копировались только
корень перехода и один вызываемый им нелистовой обработчик
запасного пути. В числе частных строк C выигрыш значительный,
815 вместо 1 246. Тем не менее .text* с GCC составила 1,621 к stock
при пороге 1,50. В Clang отношение 1,289. В обеих сборках основное
тело отличается от цели по инструкциям и прямым вызовам, несмотря
на совпадение входа. На этом этапе замеры остановлены до таймера.
Последующие варианты не используют это разделение.

Вместо копирования проверены четыре независимых изменения формы
перехода. Общая основа — [частная передача по адресу](../passing/README.md)
и для batch [предварительная проверка длины](../stride/README.md)
с обычной передачей в запасном теле. generate создаёт события
в цикле, batch читает массив пар.

| Новое изменение | С чем сравнивали в этой серии | batch GCC | batch Clang | generate GCC | generate Clang |
|---|---|---:|---:|---:|---:|
| [join](../tail/README.md) соединяет одинаковые выходы | base | 0,879 | 1,001 | 0,726 | 1,002 |
| [route](../route/README.md) переносит учёт в общую точку | join | 1,074 | 0,816 | 0,958 | 0,929 |
| [word](../word/README.md) доказывает свободный код | route | 0,955 | 0,998 | 0,982 | 1,003 |
| [bound](README.md) доказывает шесть инкрементов | word | 0,897 | 1,021 | 1,026 | 0,991 |

В таблице медианы 24 групповых медиан прямого парного отношения
времени нового варианта к указанной базе. Числа ниже единицы
соответствуют сокращению времени. Перемножать строки нельзя.
В опытах различаются порядок запусков, соперники и разброс времени.

## Сопоставление с двумя ручными C

На режим 192 группы, по два цикла, сборщика, входа, независимых
серии и базы C, шесть редакций. В каждой группе поровну AB и BA.
Показаны все превышения 1,10 и все выходы самопар за 0,95…1,05.

| Режим | Пар на группу | Групп выше 1,10 | Худшее отношение к C | Шумных контролей из 96 |
|---|---:|---:|---:|---:|
| join | 24 | 63 | 1,295 | 4 |
| route | 24 | 44 | 1,288 | 4 |
| word | 48 | 29 | 1,178 | 1 |
| bound | 24 | 2 | 1,124 | 10 |

Ни один режим не прошёл критерии переноса. В последнем измерении
две группы выше порога приходятся на batch GCC, wide и передачу
по значению. В той же серии у word для batch GCC превышение
в 31 из 48 групп. Обе просадки bound к C нельзя объяснить
просто удалением групп с шумной самопарой. Сами эти две группы
не относятся к случаям отклонения самопары. Во внешнем опыте
есть только пары с C по адресу, поэтому он не разрешает этот вопрос.

## Пересчёт сводки

Из compiler/trials/retry/bound. Скрипт проверяет идентичность
общих исходников, объектов и исполняемых файлов по всем восьми
журналам сборки, 216 различных сочетаний. Пересчёт самих групп
из сырых пар приведён в отчётах каждого этапа.

```bash
python3 -BS - <<'PY'
import csv
from pathlib import Path
from statistics import median

def table(file):
    with file.open(newline="") as stream:
        return list(csv.DictReader(stream))

history = {}
for folder, base, candidate, count in (
    ("tail", "base", "join", 24),
    ("route", "join", "route", 24),
    ("word", "route", "word", 48),
    ("bound", "word", "bound", 24),
):
    root = Path("..") / folder
    builds = sorted((root / "timings").glob("builds-*.csv"))
    assert len(builds) == 2
    for file in builds:
        seen = set()
        for row in table(file):
            key = tuple(row[k] for k in ("task", "cc", "block", "name"))
            stamps = tuple(row[k] for k in ("source", "object", "sha"))
            assert key not in seen and history.setdefault(key, stamps) == stamps
            seen.add(key)
        assert len(seen) == 144
    groups = table(root / "score/cells.csv")
    direct = [r for r in groups if r["base"] == base and r["name"] == candidate]
    controls = [r for r in groups if r["base"] == r["name"]]
    cells = [r for r in groups if r["base"] in ("inplace", "value") and r["name"] == candidate]
    assert len(controls) == len(direct) == 96 and len(cells) == 192
    mids = []
    for task in ("batch", "generate"):
        for cc in ("gcc", "clang"):
            values = [float(r["ratio"]) for r in direct if r["task"] == task and r["cc"] == cc]
            assert len(values) == 24
            mids.append(round(median(values), 3))
    ratios = [float(r["ratio"]) for r in cells]
    noise = sum(not .95 <= float(r["ratio"]) <= 1.05 for r in controls)
    assert sum(len(table(p)) for p in (root / "timings").glob("pairs-*.csv")) == count * len(groups)
    print(candidate, mids, sum(v > 1.10 for v in ratios), round(max(ratios), 3), noise)
print(len(history), "unique build keys")
PY
```
