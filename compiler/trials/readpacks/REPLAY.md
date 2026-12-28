# Проверка readpacks

В каталоге compiler/trials/readpacks. Проверка сохранённых данных без
запуска компиляторов и записи файлов. Для подсчёта цены нужны tiktoken
0.14.0 и словарь o200k_base, без сети заранее заполнить кэш. Для
[проверки переноса](screen.py) нужен Git с историей до 8752691b.

```bash
set -euo pipefail
python3 -BS ../borrowlines/model.py
python3 -BS scenarios.py
python3 -BS frozen.py
python3 -B screen.py
python3 -BS runpacks.py
python3 -BS ranges.py
python3 -BS placements.py
python3 -B grade.py --runtime
```

[План](PLAN.md) → [проверка на старых командах](SCREEN.md) →
[назначения](PROMPT.md) и [хеши](locked.json) → [журналы](sessions) →
[оценки модулей](grades.json) → [итоговые пакеты](programs.json)
и [цена](scores.csv). Индекс program отсчитывается с нуля отдельно
для E и R. [Оценщик](grade.py) использует инструменты
[первого опыта](../borrowlines/REPLAY.md). Внутреннее имя excerpt
обозначает принадлежность ко второй группе. В таблице стоит packed.
Строка отказа не дописывается ни в одной группе. grouped считает
фактические ответы в блоках, singles — чтения одного файла.
ungrouped пересчитывает цену тех же действий с полной выдачей
и без дополнительной инструкции. Это расчёт без повторного участия.

Два отчёта grade.py отличаются сравнением B4. Первый использует
обычный C, второй берёт максимум также по прямым парам с двумя
подготовленными C. Отдельная строка nova в каждом отчёте относится
к штатному пути на Python против обычного C. Каждую ячейку с медианой,
квартилями и делением по порядку запуска показывает [runpacks.py](runpacks.py).
Порядок и значения входов, расписание, хеши таблиц и исходников проверяются
при повторе. Без новой сборки нельзя подтвердить идентичность бинарников.

## Пересборка и новый запуск

В отдельном клоне той же ревизии на Linux x86-64 с Python 3.12.14.
Использовать доверенные тексты и журналы. Стенд запускает программы
без системной изоляции. Нужны компиляторы и версии из
[first/env.json](first/env.json) и [адаптеры](../bundle/FOREIGN.md).
Последние два прогона проводить на свободном CPU 0.

```bash
set -euo pipefail
out=$(mktemp -d)
kit="$out/owner"
bash ../../bootstrap/build_b4.sh --profile owner --with-series --cc gcc "$kit"
python3 -BS frozen.py --kit "$kit"
python3 -B grade.py --kit "$kit"
python3 -B grade.py --kit "$kit" --sanitize
python3 -BS runpacks.py --kit "$kit" --sanitize
python3 -BS runpacks.py --kit "$kit" --sanitize --second
python3 -BS runpacks.py --kit "$kit" --new "$out/first"
python3 -BS runpacks.py --kit "$kit" --new "$out/repeat" --second
```

[Комплект owner](sealed.json) должен совпасть по хешам с #355.
Для другого комплекта повторить сначала [пилот](../borrowlines/PILOT.md).
Для новых участников подготовить отдельную копию без locked.json,
сессий, результатов проверки, таблиц и каталогов first и repeat.
Сохранить прежние [формулы](../borrowlines/contracts), не показывать
чужие ответы. В этой копии до начала запустить frozen.py --kit "$kit"
--seal и создать пустой каталог sessions. После завершения всех
заданий один раз запустить grade.py --kit "$kit" --record.
Для новых замеров выбрать first и repeat в той же копии.
Повторить проверку от начала страницы. Не смешивать данные разных серий.
