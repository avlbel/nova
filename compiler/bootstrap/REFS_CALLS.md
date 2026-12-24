# B4. Кому принадлежит возвращаемая ссылка после вызова

> [На 120 неизменённых файлах](REFS_CORPUS.md) подключение не дало новых прогнозов. Среди успешно проверяемых библиотек не нашлось функций с результатом-ссылкой, вызывающих другие функции с таким результатом.

24 декабря 2026 года по UTC. После [#267](https://github.com/avlbel/nova/pull/267) `3284d96`. [План](REFS_CALLS_PLAN.md) `170bf67`, [регрессия](refs_calls.py) `18b819c`, [перенос](path_driver.c) и [формат](report_paths.nova) `37ea1a1`, [измерение](refs_calls_time.py) `6826b6f`.

**В отдельной сборке refs с --paths доступен ответ для двух функций с одним прямым вызовом.** На [48 заранее размеченных запросах](CALL_ROOTS.md) прежний отказ profile сменился 24 ответами с именем вызывающей функции и 24 прогнозами ошибки. Задача — быстро уточнить происхождение ссылки при работе с исходным текстом. Для выпуска кода по-прежнему обязательна полная проверка. У nova01.py и допуска комплекта B4 ничего не меняется.

## Использование

Из compiler/bootstrap с подготовленным [комплектом B4](README.md) в `$kit`.

```sh
out=$(mktemp -d)
bash build_refs.sh --paths --cc gcc "$kit" "$out/refs"
printf 'fn outer(v:&bool)->&bool{return pick(v)}\nfn pick(p:&bool)->&bool{return p}\n' | "$out/refs"
```

```json
{"prediction":{"function":"outer","returns_ref_from":["v"]}}
```

- Один исходный текст на stdin, предел 131 072 байта. Статус 0 означает прогноз, включая случай ошибки. При ошибке вместо двух показанных полей идут code, message, pos и related. Для одной функции на успехе по-прежнему только returns_ref_from. Клиенту, ожидающему определённую функцию, нужно сверить function в модуле из двух функций.
- Статус 2 с полем unknown требует обычной проверки. Например, вложенный вызов, определение третьей функции или другая арность находятся за пределами этой подстановки. При сбое ввода-вывода (1) отбросить весь вывод. Остальные условия [общего протокола](REFS.md) сохраняются.
- [Оболочка на C](refs_driver.c) управляет буферами, вызовами и потоками. Только после успешного разбора и связывания [диспетчер](path_driver.c) передаёт две декларации в [проход на Nova](SUBSTITUTE.md), который проверяет, что обе — функции нужной формы. В частности, тип результата у обеих `&i32` или у обеих `&bool`. До подстановки проверяются и те аргументы, через которые ссылка вернуться не может. Обработка одного заголовка остаётся прежней.
- На успехе есть хотя бы один корень. Номер объявления первого параметра из ответа позволяет определить вызывающую функцию по границам её заголовка. При записи проверяется принадлежность всех источников тому же заголовку. Имена выводятся один раз в лексикографическом порядке. Выбор функции независим от совпадений имён и порядка определений. Внешняя запись начинается только после подготовки целого JSON. При нехватке места выдаётся отказ.
- Обе цепочки B4 дают одинаковый C. За генерацию отвечают проверенные комплекты, далее GCC или Clang с `-std=c11 -O2 -pedantic-errors`. Доверенными остаются оболочка, нижележащая цепочка сборки и эталонная семантика на Python. Буферы разбора, связывания и ответа те же. Ветка прямого вызова обходится без дополнительных массивов для поиска по путям.

## Корректность и размер

[Протоколы](diagnostic-results/refs-calls.txt). Сверяли статус, оба потока и точный ответ. Под GCC и Clang в обычных и инструментированных сборках ASan/UBSan протоколы команд совпали. Воспроизведены и прежние серии, в том числе 5 190 запросов на развилки, 5 033 на передачи, 11 136 на прежние проверки ссылок. Это пересекающиеся тестовые группы.

| Проверка | Успех | E_ESCAPE | E_TYPE | Отказ |
|---|---:|---:|---:|---:|
| Прежние 48 модулей, исходная сборка | 0 | 0 | 0 | 48 |
| Те же модули, новая сборка | 24 | 16 | 8 | 0 |
| Перестановки, ширина и порядок ошибок | 1 128 | 672 | 2 880 | 0 |
| Границы, имена и неподдержанные формы | 13 | 0 | 2 | 26 |

Проверены имена длиной 8 192, конфликты с именами полей JSON, CRLF и многобайтовый комментарий перед ошибкой, длина вокруг предела ввода, пустой ввод, отказ чтения и записи. Для буфера ответа проверены 0, на байт меньше требуемого и точная вместимость (57 байт с именем и 180 в прежнем случае). Проверены сборка из перенесённых компонентов без Python и Git после подготовки, перемещение команды и отказ от перезаписи. Два целевых теста и все 934 теста компилятора прошли.

В [изменённых парных текстах](refs_paths_edits.py) (seed 2671, 30 000 генераций, 29 875 разных текстов) добавились 10 473 ответа, каждый сверен с Compiler. Ещё 16 108 отказов при разборе и 3 294 по профилю. Две прежние серии сохранили все 3 707 из 11 975 и 4 575 из 11 974 ответов. Это испытание точности на искусственных входах. Доля принятых текстов здесь зависит от генератора.

| Размер, байт | До | После |
|---|---:|---:|
| Сгенерированный C для --paths | 303 738 | 332 996 |
| ELF с --paths, GCC | 127 616 | 140 184 |
| ELF с --paths, Clang | 127 080 | 135 552 |

Обычный ELF и ELF с --loans совпали побайтно с прежними у каждого компилятора C. Сдвиг строк с assert в общем драйвере мог повлиять даже на бинарник без новой ветви. При подготовке изменения проверка cmp обнаружила это, в окончательной версии прежние номера строк сохранены.

## Задержка до ответа

[Все наблюдения](refs-calls-results/run.csv), [ответы, размеры, версии и отпечатки](refs-calls-results/host.json). Linux x86-64, AMD EPYC 9V74, Python 3.12.14, GCC 14.2.0, Clang 19.1.7. Привязка к CPU 0 без других испытаний. Каждый запрос запускает новый процесс. Стенд заранее знает цель f. Полный путь вызывает `python3 -S ../nova01.py --library --inspect --diagnostics json q.nova` с корректным путём к CLI. Клиент разбирает JSON и сериализует тот же узкий ответ. Эта обработка включена и при повторном обращении после отказа утилиты. Выбор цели по неизвестному модулю здесь бесплатным не предполагается, он просто не исследовался.

Таймер perf_counter_ns охватывает открытие подготовленного файла, запуск, ожидание и захват потоков. Для Python отдельно прибавлено преобразование ответа. Проверка, запись файла, сборка и прогрев вне интервала. Пробный короткий запуск исключён. По одному прогреву на сочетание текста и варианта, затем 32 раунда и те же раунды с обратным порядком заданий внутри раунда. Перестановка текстов и пяти вариантов с seed 2681. Всего 34 560 первичных запусков и 7 168 повторных через Python. Задержка варианта равна сумме с повтором в том же наблюдении. Сначала медианы по 32 раундам каждого текста, затем медианы по текстам группы. Отношения вычислены по парам в одном раунде до взятия медиан. Времена в мс.

| Тексты | Порядок | Сборка | Python | До | После | После / до | После / Python |
|---|---|---|---:|---:|---:|---:|---:|
| 48 новых | AB | gcc | 75,1652 | 76,9920 | 2,1618 | 0,0259 | 0,0268 |
| 48 новых | AB | clang | 75,1652 | 77,8427 | 2,2219 | 0,0272 | 0,0280 |
| 48 новых | BA | gcc | 73,2873 | 75,5731 | 2,2393 | 0,0271 | 0,0277 |
| 48 новых | BA | clang | 73,2873 | 75,6742 | 2,2232 | 0,0267 | 0,0271 |
| 56 прежних | AB | gcc | 74,1932 | 2,0143 | 2,1055 | 1,0323 | 0,0261 |
| 56 прежних | AB | clang | 74,1932 | 2,1463 | 2,1195 | 1,0098 | 0,0254 |
| 56 прежних | BA | gcc | 73,5306 | 2,0815 | 2,0868 | 1,0345 | 0,0258 |
| 56 прежних | BA | clang | 73,5306 | 2,1016 | 2,0262 | 0,9699 | 0,0260 |
| 4 отказа | AB | gcc | 72,8348 | 78,3442 | 75,6814 | 0,9510 | 1,0419 |
| 4 отказа | AB | clang | 72,8348 | 75,6475 | 72,6260 | 0,9710 | 1,0040 |
| 4 отказа | BA | gcc | 72,9006 | 76,1443 | 76,9071 | 1,0587 | 1,0594 |
| 4 отказа | BA | clang | 72,9006 | 75,0575 | 74,3877 | 0,9933 | 1,0241 |

- Для каждого из 48 новых текстов оба отношения ниже 0,90 в каждом порядке и на каждой сборке. Наибольшее из 384 отношений 0,0394 с округлением вверх. Все 6 144 пары с прежней сборкой в пользу новой. Основной выигрыш даёт отсутствие повторного запуска Python. Первичный отказ прежней сборки сам по себе занимал всего 2,15–2,25 мс по медианам групп.
- Для 56 прежних текстов все четыре групповые медианы ниже порога 1,10. На GCC отдельные превышения в AB и BA у 15 и 14 текстов, на Clang у 10 и 8. Список выдаёт --match. Максимум 1,506 у pair-9-bad на Clang в AB. В обоих порядках выше 1,10 на GCC оказались pair-6-bad (1,243 / 1,246) и pair-12-good (1,231 / 1,152), на Clang — pair-15-bad (1,145 / 1,165). Эти запросы не входят в новую ветвь.
- На четырёх отказах (явный тип привязки, вложенный вызов, неизвестная цель, арность) заплатили за первичный запрос и полную проверку. Медианы первой попытки 2,30–2,42 мс, с повтором в парных отношениях к Python от +0,4% до +5,9%. Ускорения на произвольном источнике из этих чисел не следует.
- Расчёт перепроверен отдельным чтением CSV, включая порядок двух серий, статусы, SHA-256 ответов, проекцию JSON, повторы, число наблюдений и медианы. Пороги пройдены. Включение ограничено сборкой --paths. Серия измеряет получение ответа от утилиты. Не измерялись RSS, время сборки, полноценные правки агентами и скорость пользовательских программ. Отдельных программ на ручных C, C++, Rust, Goose и Rattle здесь нет.

### Повторения на отдельных текстах

Каждый текст отдельно, GCC или Clang, только два сравниваемых варианта, 256 пар и их обращения. Все отношения — медианы по парам. Статус и байты проверялись при каждом запуске. Смешанная серия остаётся в отчёте без поправок.

1. До основной серии, [повтор для двух прежних версий](refs-calls-results/repeat.csv), seed 2682. Для GCC в [опыте с функциями без результата](REFS_UNIT.md) наблюдались 1,215 / 1,115 и 1,126 / 1,133. На тех же бинарниках [#263](REFS_SPAN.md) и [#265](REFS_UNIT.md) отдельно pair-9-bad дал 1,032 / 1,011 и pair-10-good дал 0,971 / 1,051.
2. После основной серии по [дополнению плана](REFS_CALLS_PLAN.md) `71aab0d`, seed 2683. Взяты три текста с превышением в обоих порядках на одной сборке, проверены под обоими компиляторами. [GCC](refs-calls-results/repeat-gcc.csv) и [Clang](refs-calls-results/repeat-clang.csv) из основной серии. Это контроль после отбора, без изменения исходного критерия.

| Текст | GCC AB / BA | Clang AB / BA |
|---|---:|---:|
| pair-6-bad | 0,991 / 1,005 | 1,042 / 1,006 |
| pair-12-good | 0,953 / 0,986 | 0,939 / 1,022 |
| pair-15-bad | 1,044 / 1,012 | 1,025 / 0,993 |

При раздельном запуске превышения порога не воспроизвелись. Причина разброса процессов остаётся неизвестной. Это ограничивает выводы о задержке одиночных запросов.

## Объём сообщений

Суммы по 48 новым текстам, tiktoken 0.14.0. Считались только сообщения процессов, с переводом строки. Полный вывод Python содержит больше сведений.

| Что передано | Байты | o200k_base | cl100k_base |
|---|---:|---:|---:|
| Отказы старой команды и полный Python | 14 526 | 4 604 | 4 532 |
| Только полный Python | 13 470 | 4 364 | 4 292 |
| Новая команда | 3 814 | 952 | 976 |
| Python с клиентской проекцией | 3 814 | 952 | 976 |

Если посредник скрывает первый отказ и фильтрует результат Python, то агент получает одинаковые байты при любом пути. Экономии контекста относительно такого клиента нет. На 56 прежних текстах обе версии refs выдали 4 404 байта, на четырёх отказах по 1 102 байта вместе с полными ответами Python.

## Воспроизведение

Из compiler/bootstrap в [окружении проекта](../../CLOUD.md), Bash с `set -euo pipefail`. Для нового замера взять рабочие файлы на `6826b6f` и сохранить историю Git как минимум до `b9ec41e`. В Clang для инструментированных проверок нужен подходящий runtime ASan/UBSan. Уже записанные данные можно проверить без запуска бинарников и без перезаписи файлов.

```sh
python3 -S refs_calls_time.py --match refs-calls-results
```

Сборки и проверка старого отказа. Для двух прежних исполняемых файлов сверяются SHA-256 по [сохранённой среде](refs-unit-results/host.json). При другом инструментальном окружении их точная реконструкция не гарантирована.

```bash
out=$(mktemp -d)
mkdir "$out/old" "$out/prior"
git archive 3284d96 -- . | tar -x -C "$out/old"
git archive b9ec41e -- . | tar -x -C "$out/prior"
for cc in gcc clang; do
    bash build_b4.sh --cc "$cc" "$out/$cc"
done
bash "$out/prior/build_refs.sh" --paths --cc gcc "$out/gcc" "$out/prev"
for cc in gcc clang; do
    for flag in base loans paths; do
        key=()
        if [[ $flag != base ]]; then key=(--"$flag"); fi
        bash "$out/old/build_refs.sh" "${key[@]}" --cc "$cc" "$out/$cc" "$out/old-$flag-$cc"
        bash build_refs.sh "${key[@]}" --cc "$cc" "$out/$cc" "$out/new-$flag-$cc"
        if [[ $flag != paths ]]; then cmp "$out/old-$flag-$cc" "$out/new-$flag-$cc"; fi
    done
done
python3 -S - "$out/old-paths-gcc" "$out/old-paths-clang" <<'PY'
import sys, refs_calls as c
from pathlib import Path
c.refs.replay([Path(t).resolve() for t in sys.argv[1:]], ((s,None) for s,a in c.frozen()))
PY
```

Проверка результатов. Инструментация включается в `refs_paths.py --kits` для двух сборок с C от B4. Полный набор тестов компилятора запускается отдельно из compiler командой `python3 -m unittest discover -v`.

```bash
{
    bash refs_isolate.sh --paths "$out/gcc" "$out/clang"
    python3 -S refs_paths.py --tools "$out/new-paths-gcc" "$out/new-paths-clang"
    python3 -S refs_paths.py --kits "$out/gcc" "$out/clang"
    for opt in '' '--unit' '--calls --count 30000'; do
        python3 -S refs_paths_edits.py $opt "$out/old-paths-gcc" "$out/new-paths-gcc" "$out/new-paths-clang"
    done
} > "$out/answers.txt"
cmp "$out/answers.txt" diagnostic-results/refs-calls.txt
```

Сохранить следующий фрагмент в `$out/recheck.py`. Чтение существующего протокола проверяет порядок, число и длительности наблюдений. При новой записи до каждого измеряемого ряда есть прогрев, результат и код проверяются при каждом запуске.

```python
from pathlib import Path
from statistics import median
import csv, json, os, sys, tempfile
from hashlib import sha256
import refs_span_time as q
base = q.base
names = ("pair-9-bad", "pair-10-good")
keys = ("old-gcc", "new-gcc")
fields = ("case", "order", "round", "key", "ns")
meta = json.loads(Path("refs-unit-results/host.json").read_text())
texts = {n:(t.encode(),base.refs.wire(a)) for n,t,a,g in q.unit_inputs() if n in names}
def jobs():
    for name in names:
        yield from base.schedule([name],256,2682,keys)
path = Path(sys.argv[1])
if len(sys.argv)>2:
    assert os.sched_getaffinity(0) == {0} and os.environ["PYTHONHASHSEED"]=="0"
    tools = dict(zip(keys,map(Path,sys.argv[2:]),strict=True))
    for k,t in tools.items():
        tools[k] = t.resolve(strict=True)
        assert sha256(t.read_bytes()).hexdigest() == meta["binaries"][k]
    with tempfile.TemporaryDirectory() as work, path.open("x") as f:
        out = csv.writer(f,lineterminator="\n")
        out.writerow(fields)
        root = Path(work)
        for name,(raw,expected) in texts.items():
            (root/"q.nova").write_bytes(raw)
            for k in keys:
                ns,status,data = base.invoke(root,tools[k])
                assert (status,data.encode()) == expected
            for order,turn,n,key in base.schedule([name],256,2682,keys):
                ns,status,data = base.invoke(root,tools[key])
                assert (status,data.encode()) == expected and n==name
                out.writerow((name,order,turn,key,ns))
times = {}
with path.open() as f:
    rows = csv.reader(f)
    assert tuple(next(rows)) == fields
    for (o,t,n,k),row in zip(jobs(),rows,strict=True):
        assert row[:4] == [n,o,str(t),k] and len(row)==5 and int(row[4])>0
        times[n,o,t,k] = int(row[4])
for n in names:
    for o in ("ab","ba"):
        x,y = [[times[n,o,t,k] for t in range(256)] for k in keys]
        print(n,o,median(x)/1e6,median(y)/1e6,median(b/a for a,b in zip(x,y,strict=True)))
```

```bash
python3 -S - refs-calls-results/repeat.csv < "$out/recheck.py"
export PYTHONHASHSEED=0
taskset -c 0 python3 -S - "$out/repeat.csv" "$out/prev" "$out/old-paths-gcc" < "$out/recheck.py"
taskset -c 0 python3 -S refs_calls_time.py --new "$out/run" \
    --tools "$out/old-paths-gcc" "$out/old-paths-clang" "$out/new-paths-gcc" "$out/new-paths-clang"
python3 -S refs_calls_time.py --match "$out/run"
```

Подсчёт объёма выдачи, в том числе всех первых отказов. Отдельно кодируется каждая строка каждого процесса, включая перевод строки.

```bash
python3 - refs-calls-results <<'PY'
from collections import defaultdict
import json, sys, tiktoken
from pathlib import Path
docs=json.loads((Path(sys.argv[1])/"host.json").read_text())["docs"]
enc=[tiktoken.get_encoding(k) for k in ("o200k_base","cl100k_base")]
counts=defaultdict(lambda:[0]*3)
for name,doc in docs.items():
    (_,raw,compact),=doc["python"]
    group="calls" if name.startswith("call-") else "single" if name.startswith("pair-") else "outside"
    for version in ("old","new"):
        reply=doc[version+"-gcc"]
        assert reply==doc[version+"-clang"]
        assert reply[-1][-1]==compact
        for line in [r[1] for r in reply]:
            t=counts[group,version]
            t[0]+=len(line.encode())
            for i,c in enumerate(enc,1):
                t[i]+=len(c.encode_ordinary(line))
    for which,line in (("python",raw),("projected",compact)):
        t=counts[group,which]
        t[0]+=len(line.encode())
        for i,c in enumerate(enc,1):
            t[i]+=len(c.encode_ordinary(line))
print(tiktoken.__version__)
for k,v in sorted(counts.items()):
    print(*k,*v)
PY
```

Повтор трёх новых случаев тем же скриптом с четырьмя заменами. Точный текст `$out/recheck.py` приведён выше. В первом вызове каждого цикла достаточно сохранённых CSV. Во втором создаётся новый файл.

```bash
python3 - "$out" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
s = (root / "recheck.py").read_text()
s = s.replace('("pair-9-bad", "pair-10-good")', '("pair-6-bad", "pair-12-good", "pair-15-bad")')
s = s.replace('keys = ("old-gcc", "new-gcc")',
              'cc = sys.argv.pop(1)\nassert cc in ("gcc","clang")\nkeys = ("old-"+cc, "new-"+cc)')
s = s.replace("refs-unit-results","refs-calls-results").replace("2682","2683")
(root / "repeat-new.py").write_text(s)
PY
for cc in gcc clang; do
    python3 -S - "$cc" "refs-calls-results/repeat-$cc.csv" < "$out/repeat-new.py"
    PYTHONHASHSEED=0 taskset -c 0 python3 -S - "$cc" "$out/repeat-$cc.csv" \
        "$out/old-paths-$cc" "$out/new-paths-$cc" < "$out/repeat-new.py"
done
```
