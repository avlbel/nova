# Чувствительность к составу пар и порядку запуска

28 декабря 2026 года по UTC. Разбор после просмотра результатов
[131072 записей](REPLAY.md) и [65537 записей](TRANSFER.md).
Цены и пороги исходных опытов сохранены. Здесь проверяем конкретный
вопрос. Могло ли удаление только одной пары каждого порядка в ячейке
изменить зачёт при лимите 1,10 к C?

Исходная ячейка содержит 16 запусков AB и 16 BA, всего 32 парных
отношения. Отбрасывание наибольшего отношения в каждой половине
даёт минимальную возможную медиану оставшихся 30. Отбрасывание
наименьших даёт максимальную. Это следует из монотонности порядковых
статистик. Для проверки перебраны все 256 способов в каждой ячейке.
Выбор независимый для каждой ячейки. Это границы устойчивости
к такому удалению, без доверительного уровня или оценки вероятности.
Отдельно взять худшую из двух медиан по 16 пар без удаления.

| Вход | Профиль | По 32 | Лучшая по 30 | Худшая по 30 | Худшая по 16 |
|---|---|---:|---:|---:|---:|
| 131072 | GCC | 12 | 12 | 11 | 11 |
| 131072 | Clang | 12 | 12 | 10 | 9 |
| 65537 | GCC | 12 | 12 | 12 | 12 |
| 65537 | Clang | 12 | 12 | 10 | 9 |

На большей длине сравниваем с плоским массивом C, на меньшей
требуем проход к обеим формам. Клиент local. Память проходит
у всех исходных запусков, удаление пар не увеличивает максимум.
При 65537 на Clang в худшем случае по 30 не проходят T0 и T1.
При разделении по порядку запуска выше лимита 7 из 384 медиан
меньшей длины, все на Clang T. Худшая 1,177985 у T0 к record,
201799, случайный порядок, первым исполнялся local. Порядок
исполнения сам по себе не доказан как причина. Размер выборки
уменьшается вдвое. В [полном повторе](REPEAT.md) без изменения
исходных критериев появился один отказ у другой программы T4.

## Проверить

Из compiler/versus_c/digitlocal сначала пересчитать replay.py
и transfer.py без аргументов для проверки целостности и пиков.
Затем для каждого порога индексы 0, 1, 2, 3 соответствуют лучшей
медиане 30, исходной 32, худшей 30 и худшей из двух по 16.
За числом зачётов идут максимум и номера не прошедших текстов.

```sh
python3 -BS - <<'PYTHON'
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

for name in ("replay", "transfer"):
    cells = defaultdict(lambda: [[], []])
    for part in ("first", "repeat"):
        with (Path(name) / part / "timing.csv").open() as f:
            for r in csv.DictReader(f):
                if not r["app"].startswith("local") or r["ref"] not in ("c", "record"):
                    continue
                key = r["cc"], r["task"]+r["app"][5:], part, r["order"], r["ref"]
                cells[key][int(r["flip"])].append(int(r["ns_app"])/int(r["ns_ref"]))
    for cc in ("gcc", "clang"):
        programs = defaultdict(list)
        for (compiler, prog, *_), pair in cells.items():
            if compiler != cc:
                continue
            a, b = map(sorted, pair)
            assert len(a) == len(b) == 16
            vals = [median(a[:i]+a[i+1:]+b[:k]+b[k+1:]) for i in range(16) for k in range(16)]
            assert (min(vals),max(vals))==(median(a[:-1]+b[:-1]),median(a[1:]+b[1:]))
            programs[prog].append((median(a[:-1]+b[:-1]), median(a+b), median(a[1:]+b[1:]),
                                   max(median(a), median(b))))
        assert len(programs) == 12
        for limit in (1.05, 1.10):
            for j in range(4):
                worst = {p: max(v[j] for v in rows) for p, rows in programs.items()}
                failed = [p for p in sorted(worst) if worst[p] > limit]
                print(name, cc, limit, j, 12-len(failed), round(max(worst.values()),6), *failed)
PYTHON
```
