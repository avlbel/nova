# B4. Поля одной прямой копии в отдельной установке

27 декабря 2026 года по UTC. После [#314](https://github.com/avlbel/nova/pull/314). [План](DIRECT_INSTALL_PLAN.md) `f8772db`, сборщик и [регрессия](../test_bootstrap_direct_host01.py) `cb2c817`, [проверка установки](record_install.py) `052d7dd`, [протокол](diagnostic-results/direct-install.txt) `4e2fb09`.

## Запуск

Выполнить из compiler/bootstrap в [окружении B4](MEMBER_INSTALL.md). Нужен новый каталог.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S emit_host.py "$out/compiler" --direct-copies
printf '%s\n' 'struct R{n:usize}' 'fn first()->usize{let r=R{n:1}' 'let q=r' 'return q.n}' > "$out/first.nova"
python3 -S "$out/compiler/nova01.py" --library --check "$out/first.nova"
python3 -S "$out/compiler/nova01.py" --library --inspect --compact-json "$out/first.nova"
```

[Сборщик](emit_host.py) выбирает профиль при установке. Сохранены [direct_host.py](direct_host.py) и предыдущий [--extended-fields](RECORD_INSTALL.md). Штатный и установленный nova01.py не принимают новый ключ. Используются те же C11, Python и правила памяти. Привязка поля переносит сведения о типе получателя, право записи проверяется для конкретной копии.

В первом let без явного типа может стоять литерал структуры или результат прямого вызова, возвращающего структуру по значению. В следующем let либо var без аннотации из имени этой переменной B4 знает тип получателя. В примере q.n связано с объявлением n в R. [Новый порядок](direct_patch.py) получает результат прямого вызова до обработки копий. Для исходного var, второй копии, явного типа или вызова метода дополнительные связи не строятся. В этом случае остаётся прежний поиск. Функции полностью проверяет Python.

## Приёмка

* [Полная серия](DIRECT_COST.md) пройдена до добавления ключа. Совпали все 276 файлов пяти установок с [манифестом](direct-cost/host.json). Оба расчёта повторены. Время заново не измерялось. В этом же клоне ещё раз проверена побайтная совместимость --extended-fields. Все 12 конфликтов старых вариантов с новым отклонены через CLI и API. Существующий каталог сохранён.
* До изменения тест останавливался на неизвестном ключе. Теперь проходят подмена цели, более ранняя E_UNKNOWN и два одноимённых поля разных типов. В каждом из трёх пакетных режимов 79 успешных ответов и 50 ошибок на 129 файлах, 22 повторные подачи и восстановление после E_B4. В примере sensor по обоим путям IR совпали 9543 байта C.
* [Проверены](DIRECT_COPIES.md) таблицы, порядок, цели и отказ запасного поиска. На 25 модулях дополнительных запросов к запасному пути нет. На второй копии и источнике var контроль с запретом поиска останавливается. На шести модулях совпали 24 набора C и сводок до и после IR под санитайзерами. Воспроизведены сборки из начальных комплектов.
* [Протокол CLI](diagnostic-results/direct-cli.txt) на 14 708 текстах совпал в обычном режиме и под санитайзерами. При сверке обычной проверки и IR по 1163 успеха. На 70 исполняемых примерах сопоставлены 700 выдач C. В 1120 запусках совпали 576 успешных исходов и 544 ожидаемых остановки.

## Повтор без изменения данных

Для --exact нужен тот же путь, поскольку он может попасть в бинарник emit. В другом клоне без --exact отдельно отмечаются несовпадения emit. Полный набор команд сравнения таблиц, работы с IR, пересборки и запуска программ приведён в [исходном протоколе](DIRECT_COPIES.md#повторение-из-compilerbootstrap).

```bash
set -euo pipefail
python3 -S record_install.py --direct --exact | cmp - diagnostic-results/direct-install.txt
python3 -S record_install.py --exact | cmp - diagnostic-results/record-install.txt
python3 -S indexed_time.py --direct --match direct-cost | cmp - direct-cost/report.txt
python3 -S indexed_audit.py --direct direct-cost | cmp - direct-cost/report.txt
(cd .. && python3 -m unittest -v test_bootstrap_direct_host01 test_bootstrap_record_host01 test_bootstrap_direct_cost01)
```
