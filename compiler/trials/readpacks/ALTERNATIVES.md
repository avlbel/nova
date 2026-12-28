# Более короткие варианты GNU diff

Дополнительная проверка после [основного сравнения](ALIGN.md)
на тех же снимках и путях. План и пороги сохранены. Для первого
варианта снять контекст в unified diff через -U0. Для второго
использовать формат RCS командой diff -n. В обоих случаях отдельно
платить за команду и текст исходного файла. Переменные метки времени
в -U0 по-прежнему сняты. В RCS нет заголовков, удалённые строки
задаются номерами и количеством. Восстановление только в памяти,
каждая пара отдельно сверена с фактической новой версией.

| Срез | --align | cat и -U0 | --align дешевле / дороже | cat и -n | --align дешевле / дороже |
|---|---:|---:|---:|---:|---:|
| 54 пары B4 | 211619 | 218170 | 44 / 9 | 208902 | 0 / 54 |
| 3 ранних | 2044 | 2167 | 3 / 0 | 1883 | 0 / 3 |
| 81 локальная | 32924 | 33534 | 81 / 0 | 28793 | 0 / 81 |

При -U0 в одной паре B4 цена равна. По всей выборке B4 относительно
-U0 экономия 3,003%, относительно -n перерасход 1,301%. На локальных
заменах перерасход к -n уже 14,347%. Необходимость объяснения RCS
в этих числах не учтена. Вариант с пояснением и независимыми
исполнителями проверен [отдельно](context/README.md).

## Пересчитать

Из compiler/trials/readpacks с GNU diff 3.10, Python 3.12.14,
tiktoken 0.14.0 и o200k_base, без записи в репозиторий. Временный
каталог используется только для подачи двух точных потоков diff.
Последние два числа показывают, в скольких парах --align дешевле
и дороже каждой альтернативы.

```bash
python3 -B - <<'PY'
import csv, json, subprocess, tempfile
from pathlib import Path
from hashlib import sha256
from align_price import requests, transfer, restore, tokens

from io import BytesIO

def rcs(data, script):
    # All line numbers refer to the original text. Only LF ends a line.
    lines = BytesIO(data).readlines()
    result = []
    pos = 0
    source = BytesIO(script)
    while line := source.readline():
        op = line[:1]
        assert op in (b"a", b"d")
        index, count = map(int, line[1:].split())
        start = index - (op == b"d")
        assert pos <= start <= len(lines) and count > 0
        result.extend(lines[pos:start])
        pos = start
        if op == b"d":
            pos += count
            assert pos <= len(lines)
        else:
            for _ in range(count):
                text = source.readline()
                assert text
                result.append(text)
    return b"".join(result+lines[pos:])

pairs = [group for label, _, _, group in requests() if label == "versions"]
pairs.extend(group for _, _, group in transfer())
with open("aligned.csv") as f:
    rows = list(csv.DictReader(f))

with tempfile.TemporaryDirectory() as folder:
    for row, files in zip(rows, pairs, strict=True):
        (old, a), (new, b) = files
        assert [old, new] == json.loads(row["paths"])
        assert [sha256(x).hexdigest() for x in (a, b)] == row["blobs"].split()
        (Path(folder)/"a").write_bytes(a)
        (Path(folder)/"b").write_bytes(b)
        for flag, apply in [("-U0", lambda x, y: restore(x,y,old,new)), ("-n", rcs)]:
            cmd = ["diff", flag, "--label", old, "--label", new, "--", "a", "b"]
            p = subprocess.run(cmd, cwd=folder, env={"LC_ALL":"C"}, capture_output=True)
            assert p.returncode == 1 and not p.stderr
            assert apply(a, p.stdout) == b
            row[flag] = (tokens(f"cat -- {old}") + tokens(a.decode()) +
                         tokens(f"diff {flag} -- {old} {new}") + tokens(p.stdout.decode()))

for group in [rows[:54], rows[54:57], rows[57:]]:
    a = [int(r["align"]) for r in group]
    for flag in ("-U0", "-n"):
        z = [r[flag] for r in group]
        print(len(a), flag, sum(a), sum(z), round(100*(1-sum(a)/sum(z)), 3),
              sum(x < y for x,y in zip(a,z)), sum(x > y for x,y in zip(a,z)))
PY
```
