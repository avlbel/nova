# B4. Ссылка на структуру в сборке refs с --paths

24 декабря 2026 года по UTC. После [#270](https://github.com/avlbel/nova/pull/270) `8a00f90`. [План](REFS_RECORDS_PLAN.md) `96f3c8c`, [регрессия](refs_records.py) `c995f6f`, [подключение](path_driver.c) `adbadd7`, [измерение](refs_calls_time.py) и сверка `6ea37b8`.

**Отдельная сборка --paths получила первый подтверждённый ответ на целом файле проекта из [закреплённого среза](REFS_CORPUS.md).** В примере choose две декларации — структура и функция. До подключения команда отказывалась с причиной profile. Теперь для одной функции возвращается список без дополнительного поля function.

## Запуск

В compiler/bootstrap. Нужен [комплект B4](README.md) в `$kit`.

```sh
out=$(mktemp -d)
bash build_refs.sh --paths --cc gcc "$kit" "$out/refs"
"$out/refs" < ../examples/v01/choose.nova
```

```json
{"prediction":{"returns_ref_from":["a","b"]}}
```

Статус 0 означает прогноз, включая первую ошибку. При статусе 2 требуется полная проверка, при 1 нужно отбросить весь вывод. Предел 131 072 байта. Это подсказка о происхождении ссылок для агента. Выпуск возможен только после обычной проверки. Допуск B4, семантика языка и nova01.py не менялись.

## Разделение двух случаев

[Общий драйвер](refs_driver.c) передаёт таблицы успешного разбора и связывания. В --paths массив codes живёт до конца обработки независимо от статуса. Для совпадения типов важны коды имён из той же индексации. У обычной сборки и --loans массив по-прежнему освобождается сразу после связывания. --paths дольше держит одно машинное слово на токен, в том числе на коротком пути. Отдельных копий таблицы нет.

В [формирователе на Nova](report_paths.nova) и диспетчере одинаковый предикат. Только два заголовка с телами ведут к [подстановке](REFS_CALLS.md) и успешному ответу с именем вызывающей функции. Несколько деклараций иного состава проходят [проверку структур](RECORD_ROOTS.md). Она требует ровно одну функцию среди плоских struct, общие ссылки на один объявленный тип и простые условия, копии и возвраты. На ошибке доступны прежние code, message, pos и related. Если неподдержанное выражение или объявление исключает прогноз, клиент получает отказ целиком. Единственный заголовок сохраняет прежний маршрут. Управление ресурсами и потоками остаётся в C. Генератору B4, оболочке и нижележащей цепочке по-прежнему требуется доверие.

## Корректность

[Протоколы](diagnostic-results/refs-records.txt). Старые программы собраны по Git, на прежнем коде новый тест упал на choose. Обычная и инструментированная серии команд с GCC и Clang совпали по статусам, потокам и байтам. Для ответов проверялись лексикографический порядок уникальных имён и первая ошибка. Две цепочки B4 дали одинаковый C. Полный набор из 935 тестов прошёл.

| Набор | Всего | Источники | E_TYPE | Без прогноза |
|---|---:|---:|---:|---:|
| Размеченные примеры до подключения | 11 | 0 | 0 | 11 |
| Те же примеры после | 11 | 7 | 4 | 0 |
| Разные ветви, условия и объявления | 4 608 | 2 538 | 2 070 | 0 |
| Границы и неподдержанные формы | 45 | 10 | 1 | 34 |
| Изменённые тексты | 29 919 | 5 793 | 4 712 | 19 414 |
| Целые файлы | 120 | 1 | 0 | 119 |

- Для 29 919 разных текстов из 30 000 генераций с seed 2691 сравнены оба прежних и оба новых бинарника, результат [прохода на таблицах](record_roots_check.py) и каждый прогноз с Compiler. Отказы разделились на 16 313 при разборе и 3 101 по профилю. Среди файлов 111 отказов по профилю, 2 при разборе и 6 при связывании. Единственная перемена — choose. В группах прежних правок сохранены все 3 707, 4 575 и 10 473 ответа соответственно. Полнота на произвольном тексте не предполагается.
- Серия --kits включает ASan/UBSan для двух инструментированных утилит. Проверены пустой вход, предел, превышение на байт, ошибочные потоки, CRLF и многобайтовый комментарий, длинные имена, 1 027 параметров, вложенность до 4 096 по построению. Для буфера ответа проверены 0, недостаток в один байт и точная вместимость 46, 57 и 180 байт. Установка и перенос утилиты после подготовки комплекта проходят без Git и Python. Большие серии правок запускались на обычных бинарниках.
- Генерируемый C вырос с 332 996 до 351 050 байт. ELF с --paths на GCC с 140 184 до 144 488 байт, на Clang с 135 552 до 144 024. Бинарники двух остальных режимов совпали побайтно с базой на каждом компиляторе C. Дополнительные затраты на сборку и пиковый RSS процесса в этой серии не измерялись.

## Время запроса

[Наблюдения](refs-records-results/run.csv) и [окружение, хеши и ответы](refs-records-results/host.json). Одна команда на подготовленный файл, при отказе ещё и повтор с полной проверкой. CLI на Python запускается с --library --inspect --diagnostics json. Цель известна заранее. Клиент разбирает JSON и сериализует тот же узкий ответ, время обработки включено и для повторов. В результате клиент может отдать модели те же байты независимо от выбора реализации. Отдельной экономии токенов относительно такого клиента или оценки успешности правки здесь нет.

Условия [предыдущего сравнения](REFS_CALLS.md), Linux x86-64, AMD EPYC 9V74, CPython 3.12.14, GCC 14.2, Clang 19.1.7, C11 -O2, CPU 0 без других испытаний. Учитываются чтение файла и захват потоков, исключены его запись, сборка, прогрев и контроль. Короткий пробный запуск исключён. Один прогрев для каждого сочетания, затем 32 раунда с seed 2711 и те же раунды с обращением порядка заданий внутри раунда. 123 текста, пять вариантов, 39 360 первичных запросов и 3 456 повторов. Медианы по 32 раундам текста, затем медианы по текстам группы. Сначала берутся отношения в парах одного раунда. Время в мс.

| Тексты | Порядок | Сборка | Python | До | После | После / до | После / Python |
|---|---|---|---:|---:|---:|---:|---:|
| 11 новых | AB | gcc | 62,9581 | 63,1819 | 2,1327 | 0,0301 | 0,0302 |
| 11 новых | AB | clang | 62,9581 | 63,9688 | 1,9599 | 0,0288 | 0,0287 |
| 11 новых | BA | gcc | 65,4564 | 64,4828 | 1,8538 | 0,0266 | 0,0275 |
| 11 новых | BA | clang | 65,4564 | 67,7948 | 2,0519 | 0,0272 | 0,0269 |
| 48 вызовов | AB | gcc | 62,3011 | 1,7013 | 1,6265 | 1,0155 | 0,0247 |
| 48 вызовов | AB | clang | 62,3011 | 1,7069 | 1,6210 | 1,0100 | 0,0246 |
| 48 вызовов | BA | gcc | 65,8612 | 1,8807 | 1,7157 | 0,9952 | 0,0248 |
| 48 вызовов | BA | clang | 65,8612 | 1,8069 | 1,8460 | 1,0130 | 0,0250 |
| 56 одиночных | AB | gcc | 63,3527 | 1,5246 | 1,6038 | 1,0181 | 0,0238 |
| 56 одиночных | AB | clang | 63,3527 | 1,5539 | 1,6370 | 1,0114 | 0,0240 |
| 56 одиночных | BA | gcc | 65,2514 | 1,8872 | 1,8827 | 0,9790 | 0,0252 |
| 56 одиночных | BA | clang | 65,2514 | 1,7387 | 1,8132 | 1,0125 | 0,0254 |
| 8 отказов | AB | gcc | 63,3452 | 64,0697 | 62,6249 | 0,9966 | 0,9933 |
| 8 отказов | AB | clang | 63,3452 | 63,2020 | 61,5399 | 0,9922 | 1,0035 |
| 8 отказов | BA | gcc | 64,1910 | 66,0276 | 64,8136 | 0,9973 | 1,0130 |
| 8 отказов | BA | clang | 64,1910 | 65,1498 | 63,5906 | 0,9914 | 1,0073 |

- На каждом новом примере оба отношения ниже порога 0,90 в каждой серии. Максимум 0,0386 при округлении вверх. На самом choose (record-1) 1,85–2,05 мс вместо 60,71–68,55 мс с повтором. Основной выигрыш даёт устранение запуска Python при получении этого узкого ответа.
- У 48 вызовов и 56 одиночных запросов все медианы групп ниже порога 1,10. Отдельно у вызовов выше 1,10 оказались 13 / 6 текстов на GCC и 9 / 10 на Clang (AB / BA). У одиночных запросов 7 / 10 и 9 / 11. Список выдаёт --match. Максимум по обеим группам 1,431 в AB на Clang.
- На восьми отказах первая попытка сама занимала 1,60–2,09 мс в медианах групп, после неё следовала полная проверка. В парных отношениях к Python итоговая задержка отличалась от −0,7% до +1,3%. Медиана отношений может оказаться ниже единицы даже при дополнительной работе, так как процессы запускаются отдельно. Данных об ускорении на отказах нет.
- Независимым чтением CSV проверены расписание, ответы, статусы, повторы и медианы. Все заранее заданные пороги пройдены. Небольшой профиль и выборка не позволяют рекомендовать утилиту на каждом файле. Время исполнения программ и отдельные реализации на C, C++, Rust, Goose и Rattle не сравнивались.

### Проверка отдельных замедлений

На четырёх случаях выше 1,10 в обоих порядках выполнен [отдельный повтор](refs-records-results/repeat.csv) по плану. Под тем же компилятором C только старый и новый бинарники, один текст за раз, прогрев, 256 пар и их обращения с seed 2712. Фильтр по предыдущей серии не даёт независимую выборку из всех текстов. Исходный результат не пересчитывался с добавлением повторов.

| Текст | Сборка | Основная серия AB / BA | Отдельная серия AB / BA |
|---|---|---|---|
| call-31 | gcc | 1,166 / 1,123 | 1,037 / 0,998 |
| call-36 | gcc | 1,145 / 1,179 | 1,002 / 1,006 |
| pair-22-good | gcc | 1,145 / 1,127 | 1,045 / 1,026 |
| pair-8-bad | clang | 1,101 / 1,196 | 0,984 / 0,982 |

Порог при повторе не превышен ни на одном из этих текстов. Причина разброса между отдельными процессами не установлена.

## Воспроизведение

Из compiler/bootstrap в [окружении Cloud](../../CLOUD.md). Проверка сохранённой серии без сборки и изменения данных — `python3 -S refs_calls_time.py --records --match refs-records-results`. Протоколы трёх прежних серий и [парных запросов](REFS_CALLS.md) также перечитаны. Для новой серии взять рабочие файлы на `6ea37b8` и полную историю с объектами `3284d96`. Сравнение с опубликованными протоколами выполнять с сохранённой копией каталога diagnostic-results из итоговой версии.

```bash
set -euo pipefail
out=$(mktemp -d)
mkdir "$out/old"
git archive 8a00f90 -- . |tar -x -C "$out/old"
for cc in gcc clang;do
    bash build_b4.sh --cc "$cc" "$out/$cc"
    for flag in base loans paths;do
        key=(); if [[ $flag != base ]];then key=(--"$flag");fi
        bash "$out/old/build_refs.sh" "${key[@]}" --cc "$cc" "$out/$cc" "$out/old-$flag-$cc"
    done
    echo "$cc ok"
done
for cc in gcc clang;do
for flag in base loans paths;do
  key=(); if [[ $flag != base ]];then key=(--"$flag");fi
  bash build_refs.sh "${key[@]}" --cc "$cc" "$out/$cc" "$out/new-$flag-$cc"
  if [[ $flag != paths ]];then cmp "$out/old-$flag-$cc" "$out/new-$flag-$cc";fi
  stat -c '%n %s' "$out"/{old,new}-$flag-$cc
done
done
{
python3 -S - "$out/old-paths-gcc" "$out/old-paths-clang" <<'PY'
from pathlib import Path
import refs_check as r, record_roots_cases as c, sys
r.replay([Path(t).resolve() for t in sys.argv[1:]],((s.encode(),None) for s,a in c.directed()))
PY
bash refs_isolate.sh --paths "$out/gcc" "$out/clang"
python3 -S refs_paths.py --tools "$out/new-paths-gcc" "$out/new-paths-clang"
python3 -S refs_paths.py --kits "$out/gcc" "$out/clang"
for opt in '' '--unit' '--calls --count 30000'; do
    python3 -S refs_paths_edits.py $opt "$out/old-paths-gcc" "$out/new-paths-gcc" "$out/new-paths-clang"
done
python3 -S refs_records.py "$out/old-paths-gcc" "$out/old-paths-clang" "$out/new-paths-gcc" "$out/new-paths-clang" "$out/gcc" "$out/clang"
} > "$out/answers"
cmp "$out/answers" diagnostic-results/refs-records.txt
```

Время записывается только в новый каталог. Не запускать одновременно другие испытания.

```bash
PYTHONHASHSEED=0 taskset -c 0 python3 -S refs_calls_time.py --records --new "$out/run" \
    --tools "$out/old-paths-gcc" "$out/old-paths-clang" "$out/new-paths-gcc" "$out/new-paths-clang"
python3 -S refs_calls_time.py --records --match "$out/run"
```

Для пересчёта отдельного повтора сохранить блок в `$out/repeat.py`. Первый запуск читает архив, второй создаёт новую серию со своими наблюдениями основной серии. Для новой серии нужен тот же набор бинарников, что при её первичном замере.

```python
from hashlib import sha256
from pathlib import Path
from statistics import median
import csv, json, os, sys, tempfile
import refs_calls_time as study

base = study.base
root = Path(sys.argv[1])
meta = json.loads((root / "host.json").read_text())
texts = {n:(t.encode(),base.refs.wire(a)) for n,t,a,g in study.record_inputs()
         if g in ("calls","short")}
data = {}
with (root / "run.csv").open() as f:
    for row in csv.DictReader(f):
        n = row["case"]
        if n in texts:
            assert not int(row["fallback_ns"])
            data[n,row["key"],row["order"],int(row["round"])] = int(row["ns"])
cases = []
for cc in ("gcc","clang"):
    for n in texts:
        def ratio(o):
            return median(data[n,"new-"+cc,o,i]/data[n,"old-"+cc,o,i] for i in range(32))
        if min(map(ratio,("ab","ba"))) > 1.10:
            cases.append((cc,n))
print("repeat", cases)
def jobs():
    for cc,n in cases:
        for o,t,k,v in base.schedule([n],256,2712,("old-"+cc,"new-"+cc)):
            yield cc,n,o,t,v
path = Path(sys.argv[2])
fields = ("cc","case","order","round","key","ns")
if len(sys.argv)>3:
    assert os.sched_getaffinity(0) == {0} and os.environ["PYTHONHASHSEED"]=="0"
    tools = dict(zip(study.KEYS[1:],map(Path,sys.argv[3:]),strict=True))
    for k,t in tools.items():
        tools[k] = t.resolve(strict=True)
        assert sha256(t.read_bytes()).hexdigest() == meta["binaries"][k]
    with tempfile.TemporaryDirectory() as work, path.open("x") as f:
        out = csv.writer(f,lineterminator="\n")
        out.writerow(fields)
        folder = Path(work)
        last = None
        for cc,n,o,t,v in jobs():
            if last!=(cc,n):
                raw,expected = texts[n]
                (folder/"q.nova").write_bytes(raw)
                for k in ("old-"+cc,"new-"+cc):
                    _,status,answer = base.invoke(folder,tools[k])
                    assert (status,answer.encode()) == expected
                last = cc,n
            ns,status,answer = base.invoke(folder,tools[v])
            assert (status,answer.encode()) == expected
            out.writerow((cc,n,o,t,v,ns))
times = {}
with path.open() as f:
    rows = csv.reader(f)
    assert tuple(next(rows)) == fields
    for event,row in zip(jobs(),rows,strict=True):
        assert row[:-1] == list(map(str,event)) and event not in times and int(row[-1])>0
        times[event] = int(row[-1])
for cc,n in cases:
    for o in ("ab","ba"):
        x,y = [[times[cc,n,o,t,k+"-"+cc] for t in range(256)] for k in ("old","new")]
        print(cc,n,o,median(x)/1e6,median(y)/1e6,median(b/a for a,b in zip(x,y,strict=True)))
```

```bash
python3 -S - refs-records-results refs-records-results/repeat.csv < "$out/repeat.py"
PYTHONHASHSEED=0 taskset -c 0 python3 -S - "$out/run" "$out/repeat.csv" \
    "$out/old-paths-gcc" "$out/old-paths-clang" "$out/new-paths-gcc" "$out/new-paths-clang" < "$out/repeat.py"
```
