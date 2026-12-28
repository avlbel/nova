# Обновление от промежуточной версии

После [опыта по строкам](retained/README.md).
[Правило отбора до расчётов](TRIPLES_PLAN.md) cc10b634.
Архив содержит только изменения, без оценки того, как часто
агенты действительно теряют основание.

## Повторение

Из compiler/trials/readpacks при наличии истории Git и GNU diff.
Сверяются оба текста каждого из 54 переходов и каждый скрипт
из [архива](seen_prices.csv). Старый декодер получает даже точную
длину C. Простая команда diff -n её не передаёт. Для каждой
соседней пары переходов печатаются короткие SHA B и C, имя файла,
признак равенства размеров A и B и результат применения скрипта
B→C к A. Последняя строка показывает распределение исходов.

```bash
python3 -BS - <<'PY'
from collections import Counter
import csv
from pathlib import Path
import rcs_packet as rcs
from rcs_price import pairs
from seen import decode, digest, reply

assert __debug__
previous = {}
counts = Counter()
with open("seen_prices.csv", newline="") as src:
    for pair, row in zip(pairs(), csv.DictReader(src), strict=True):
        sample, commit, base, files, _ = pair
        if sample != "versions":
            continue
        (name, b), (path, c) = files
        assert name[4:] == path[4:] and b != c
        assert (commit, base) == (row["episode"], row["base"])
        assert [digest(b), digest(c)] == row["blobs"].split()
        script = rcs._diff(b, c)
        assert digest(script) == row["diff_hash"]
        assert rcs._restore(b, script, len(c)) == c
        fresh = reply(digest(b), b, c)
        assert fresh.startswith(b"RCS ") and decode(fresh, b, digest(b)) == c
        prior = previous.get(name)
        previous[name] = (commit, b, c)
        if prior is None:
            continue
        revision, a, mid = prior
        assert mid == b and a != b
        stale = reply(digest(a), b, c)
        assert stale.startswith(b"STALE ") and decode(stale, a, digest(a)) == c
        try:
            result = "exact" if rcs._restore(a, script, len(c)) == c else "wrong"
        except ValueError:
            result = "refused"
        print(revision[:8], commit[:8], Path(name).name, len(a) == len(b), result)
        counts[len(a) == len(b), result] += 1
assert len(previous) + counts.total() == 54
print(counts)
PY
```

## Результат по Git

В девяти файлах 45 перекрывающихся троек. Все 54 перехода верно
восстановились со своим основанием. Во всех 45 случаях со сдвигом
на одну версию отправитель с проверкой ответил STALE и вернул
ожидаемый новый текст. У простого применения дельты с известной
длиной результата 45 отказов. Скрытого искажения на этом наборе
не обнаружено. Ни в одном случае длины A и B не были равны.

## Контрпример с той же длиной

[Дополнительный план](TRIPLES_PLAN.md) 0b9de288 составлен после
проверки истории. Отдельно проверим случай с независимыми изменениями
двух констант. Из compiler/trials/readpacks указать доверенный
каталог B4 owner в переменной KIT. При его отсутствии сначала
выполнить следующие команды в той же оболочке

```bash
export KIT="$(mktemp -d)/owner"
bash ../../bootstrap/build_b4.sh --profile owner "$KIT"
```

Проверка с обоими C-компиляторами

```bash
python3 -BS - <<'PY'
from pathlib import Path
import os, subprocess as sp, tempfile
import rcs_packet as rcs
from seen import decode, digest, reply

assert __debug__
a = b"""// Read two independent parameters. Add the current bias to the current rate.
// Both parameters can change between updates of this library.
fn rate() -> usize { return 7 }
fn bias() -> usize { return 1 }
fn score() -> usize { return rate() + bias() }
"""
b = a.replace(b"return 7", b"return 9")
c = b.replace(b"return 1", b"return 2")
script = rcs._diff(b, c)
assert reply(digest(b),b,c).startswith(b"RCS ")
wrong = rcs._restore(a, script, len(c))
assert len(a)==len(b)==len(c)==len(wrong) and wrong!=c
full = reply(digest(a),b,c)
assert full.startswith(b"STALE ") and decode(full,a,digest(a))==c
kit = Path(os.environ["KIT"]).resolve(strict=True)
main = b'\n#include <stdio.h>\nint main(void){printf("%zu\\n", fn_score());return 0;}\n'
with tempfile.TemporaryDirectory() as work:
    for name,text,n in [("A",a,8),("B",b,10),("C",c,11),("wrong",wrong,9)]:
        src = sp.check_output(["bash",kit/"c11.sh","--diagnostics=json"],input=text)
        for cc in ("gcc","clang"):
            exe = Path(work)/cc
            sp.run([cc,"-std=c11","-pedantic-errors","-O2","-x","c","-","-o",exe],
                   input=src+main,check=True)
            out = sp.check_output([exe])
            assert out==f"{n}\n".encode()
            print(name,cc,len(text),n)
PY
```

Все четыре текста по 252 байта. У A, B и C результат 8, 10 и 11
соответственно. При применении команд от B к A получилось 9 в обеих
сборках. Пропущено изменение первой константы. Копия новой версии,
полученная через STALE, совпала с C. Ошибка возникает до передачи
в B4. Проверять только длину результата недостаточно. В частности,
даже когда полный текст можно запросить вручную, причина такого
запроса может быть незаметна. Этот пример не измеряет частоту ошибок
настоящих правок. При независимом хранении отпечатка C можно
обнаружить ошибку также по несовпадению результата.
