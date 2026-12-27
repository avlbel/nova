# B4. Отдельная установка расширенного поиска полей

27 декабря 2026 года по UTC. После [#310](https://github.com/avlbel/nova/pull/310) на `e500d15`. [План](RECORD_INSTALL_PLAN.md) `4d27094`, сборщик и проверка потребителя `c87d976`, [сверка установки](record_install.py) `8940bb2` и `9a19aae`.

## Использование

Из compiler/bootstrap в [окружении B4](MEMBER_INSTALL.md). Для сборки нужен новый каталог.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S emit_host.py "$out/compiler" --extended-fields
printf '%s\n' 'struct R{n:usize}' 'fn first()->usize{let r=R{n:1}' 'return r.n}' > "$out/first.nova"
python3 -S "$out/compiler/nova01.py" --library --check "$out/first.nova"
```

[Сборщик](emit_host.py) выбирает прежнюю композицию whole_host с порядком record_patch.ordered. Старый [вход](record_host.py) вызывает тот же путь. В установленной nova01.py ключа нет. Совмещение с любым из 11 старых вариантов отклоняется через CLI и API до создания каталога. Существующий каталог сохраняется. Короткий --record и полный --records по-прежнему дают одинаковые файлы.

Nova передаёт потребителю Python связи с объявлениями полей параметров, индексов, снимков, результатов вызова, литералов структур и некоторых локальных копий. [Проверены](RECORD_FIELDS.md) все 942 цели в генераторе, 468 в расширенном разборе и 549 на 79 файлах. Обычная проверка типа, прав записи и порядка ошибок сохраняется. Если связь неизвестна, потребитель ищет поле обычным способом. Для копии литерала и более длинной цепочки в тесте связи нет. [Следующий вариант](DIRECT_COPIES.md) расширяет этот набор отдельно.

## Что сверено

* В [пяти установках](diagnostic-results/record-install.txt) совпали с [измеренной конфигурацией](record-cost/host.json) все 276 файлов, включая emit по прежнему пути. [Два расчёта](RECORD_FULL.md) совпали с сохранённым отчётом. Вывод о цене относится к этим установкам и контролю --members. Время заново не снималось.
* В каждом из трёх режимов серии по 129 файлам `9c1cc11` совпали 79 успехов, 37 E_TYPE, 11 E_UNKNOWN, 2 E_SYNTAX. Проверены повтор, соседство E_B4 и возврат к прежнему ответу. Первый прогон теста запросил сразу 20 путей при ограничении 16. Исправлен помощник теста, теперь он подаёт 16 и 4. Все тексты сохранены. Для sensor совпали 9543 байта C при проверке преобразований IR.
* [Проверка потребителя](../test_bootstrap_record_host01.py) до изменения получала отказ на неизвестном ключе. Теперь проверены поля одного имени в структурах разных типов, неверная цель, приоритет более ранней ошибки и доступ через изменяемую копию.
* Воспроизведены [комплект](diagnostic-results/record-kit.txt), [первичная сборка](diagnostic-results/record-seed.txt), [прежняя установка](diagnostic-results/member-install.txt) и [протокол CLI](diagnostic-results/record-cli.txt). В последнем контроль для расширения — method_host.py. По 13 513 текстов без санитайзеров и с ними, 926 и 803 проверки команд. Отдельно 640 выдач C, 528 успешных исполнений и 496 ожидаемых остановок из 1024. Весь набор из compiler прошёл 992 теста.

## Повтор без изменения данных

Для строгого --exact нужен тот же путь, поскольку он может попасть в бинарник emit. В другом клоне без --exact отдельно отмечаются несовпадения emit. Сопоставлять такие установки с измеренными как побайтно одинаковые нельзя.

```bash
set -euo pipefail
python3 -S record_install.py --exact | cmp - diagnostic-results/record-install.txt
python3 -S member_install.py --exact | cmp - diagnostic-results/member-install.txt
python3 -S indexed_time.py --profiles --match record-cost | cmp - record-cost/report.txt
python3 -S indexed_audit.py --profiles record-cost | cmp - record-cost/report.txt
bash profile_kit.sh record | cmp - diagnostic-results/record-kit.txt
python3 -S profile_seed.py --records | cmp - diagnostic-results/record-seed.txt
out=$(mktemp -d)
python3 -S record_cli.py > "$out/cli"
python3 -S record_cli.py --sanitize >> "$out/cli"
python3 -S record_cli.py --run >> "$out/cli"
cmp "$out/cli" diagnostic-results/record-cli.txt
(cd .. && python3 -m unittest -v test_bootstrap_record_host01)
```
