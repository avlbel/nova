# B3. Совмещённый адаптер в отдельной сборке B4

24 декабря 2026 года по UTC. [Опыт на готовом ответе](STREAM.md), [план полного измерения](STREAM_CYCLE_PLAN.md), [установка](stream_time.py) и [проверка команд](emit_audit.py) `f2b981f`. Критерии повтора закреплены в `762a460`. Ветка продолжает работу с парсером полного модуля и проверяет, можно ли убрать выделение списка всех узлов, сохранив специальные пути для коротких выражений.

## Как воспользоваться

Из compiler/bootstrap в [окружении проекта](../../CLOUD.md). Задайте новый каталог. Для второй сборки замените gcc на clang.

```bash
out=$(mktemp -d)
python3 -S stream_time.py --install "$out/combined" --cc gcc
python3 -S "$out/combined/nova01.py" --library --check ../examples/v01/choose.nova
```

Сначала [whole_host.py](whole_host.py) получает от генератора --places весь разборщик и весь генератор. Сверяет выпуски C, включая повтор после сборки генератора из полученного C. Затем в копии установки меняются tree_adapter.py и materialize.py. Стенд проверяет хеши исходников и уникальность замен. При изменении исходника нужен пересмотр. Потоковое восстановление касается таблицы узлов выражений. Сами байты ответа, объекты Node и полный семантический обход остаются. Для первого перевода, запуска этой копии CLI и контроля нужна среда Python. [Автономный генератор библиотек](KIT.md) от этой установки не зависит. Ни ключа --stream для штатного nova01.py, ни изменения обычного --places нет.

## Что проверено

- Выпуск C для обоих компиляторов совпал с --places. Определения генератора занимают 343 538 байт. При разборе используется вариант декодера из установленного каталога. [Проверка загрузчика](TRANSFER.md) защищает от случайного повторного импорта исходного модуля при испытании копии.
- `emit_audit.py --stream` дал тот же [протокол](diagnostic-results/cli-after.txt), что и --places. Девять режимов по 524 случая, всего 4 716 сопоставлений с Python. Сверялись статус, потоки, файлы и контрольная сумма ответов, включая диагностику обоих форматов. Ещё 162 запроса с неподдержанной привязкой находятся вне сравнения. Проверка [расширения под ASan/UBSan](diagnostic-results/cli-san.txt) совпала на 41 328 примерах для каждой сборки, включая 553 вне профиля. Эти числа не являются количеством запусков CLI под санитайзерами.
- Из [восьми групп правок](CLI_REPLAY.md) выбраны две заранее, 0 и 7. На 8 471 правке совпали протоколы этих групп с [предыдущей установкой](diagnostic-results/edits.txt), включая хеши входов и ответов. 8 384 правки сверены с Python, 87 с условной привязкой только между двумя установками с GCC и Clang. Сверяется попадание E_B4 на одну из позиций let. Остальные шесть групп на совмещённом варианте здесь не проверялись.
- На `f2b981f` прошли все 919 тестов unittest. Это проверка репозитория в целом. Самостоятельный прогон тестов на установленной копии не подразумевается.

## Время и память

Окончательного вывода по полному пути пока нет. До потери связи с машиной первая серия из 10 752 отсчётов завершила встроенные проверки. Результат повтора и сохранность обоих наборов ещё нужно установить. Числа этого опыта не участвуют в решении об интеграции до публикации и повторного чтения исходных данных. Самостоятельная установка остаётся явным выбором.

## Повторение

Из compiler/bootstrap. При сверке протоколов целиком нужны те же версии системных компиляторов. Для санитайзеров Clang могут требоваться отдельные заголовки и библиотеки.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S stream_time.py --check > "$out/decoder"
cmp "$out/decoder" stream-check.txt
python3 -S emit_audit.py --stream > "$out/cli"
cmp "$out/cli" diagnostic-results/cli-after.txt
python3 -S emit_audit.py --stream --sanitize --random 10000 > "$out/san"
cmp "$out/san" diagnostic-results/cli-san.txt
for group in 0 7; do
python3 -S - "$group" > "$out/group-$group" <<'PY'
from pathlib import Path
import tempfile,sys
import diagnostic_cli as d
import stream_time as s
i=int(sys.argv[1])
with tempfile.TemporaryDirectory() as work:
    root=Path(work)
    runs=[d.host.build(root/"python",None)]
    runs.extend(s.build(root/cc,cc) for cc in ("gcc","clang"))
    d.cli.audit(root,False,0,1,0,None,runs,d.cases(root,runs,i,8))
PY
done
cmp <(tail -2 "$out/group-0") <(head -2 diagnostic-results/edits.txt)
cmp <(tail -2 "$out/group-7") <(tail -2 diagnostic-results/edits.txt)
```

Только для новой серии на свободном ядре, без одновременных проверок проекта. Два запуска оценивать по отдельности. В каждом 12 текстов, 7 вариантов, 32 раунда и обратный порядок, повторный разбор и новый процесс.

```bash
set -euo pipefail
out=$(mktemp -d)
for i in 1 2; do
    taskset -c 0 python3 -S tree_time.py --stream --new "$out/run$i"
    python3 -S tree_time.py --stream --match "$out/run$i"
    python3 -S whole_summary.py --stream "$out/run$i"
done
```
