# Проверка объектов и цена сборки

Из compiler/trials/retry/limited на Linux x86-64 с Python 3.10+ без
-O, GCC, Clang и GNU Binutils. [План и пороги](COST_PLAN.md). Для
проверки цифр из сохранённой серии достаточно Python и diff. Автономный тест
[check_build.py](check_build.py) использует искусственные времена и объекты.

```bash
set -eo pipefail
tmp=$(mktemp -d)
python3 -BS check_build.py
python3 -BS build_report.py checks runs "$tmp/score"
diff -ru score "$tmp/score"
```

Для восстановления 48 исходников C по журналам без запуска GCC
и Clang нужны также diff и patch. Папка назначения должна быть новой.

```bash
python3 -BS build_cost.py restore "$tmp/c" checks
```

## Новая серия

Использовать отдельные каталоги вне клона. Нужен прежний набор
векторов или его воспроизведение первой командой генерации.
Для regress.py нужны библиотеки ASan и UBSan обоих компиляторов.
Если ресурсы Clang установлены отдельно, указать каталог с include
и lib в CLANG_SAN_RESOURCE. На интервале измерений не запускать
постороннюю нагрузку.

```bash
set -eo pipefail
tmp=$(mktemp -d)
python3 -BS ../vectors.py --new "$tmp/vectors" | cmp ../vectors.json -
python3 -BS check_limited.py | cmp audit.tsv -
python3 -BS regress.py | cmp regress.txt -
python3 -BS check_build.py
python3 -BS build_cost.py prepare "$tmp/vectors" "$tmp/c" "$tmp/checks"
taskset -c 0 python3 -BS build_cost.py measure "$tmp/c" "$tmp/checks" "$tmp/runs"
python3 -BS build_report.py "$tmp/checks" "$tmp/runs" "$tmp/score"
```

[Стенд](build_cost.py) использует [прежние функции](../targeted/cost.py)
для сборки, проверки объектов и вызовов simulate. В checks/checked.jsonl
96 записей с ключом (task, cc, block, arm). Поля source и object содержат
SHA-256 файла C с адаптером и объекта от solution.c. Поля probe, short,
wide и simulate содержат SHA-256 ожидаемых ответов после побайтной
сверки. Поля public и exports дают число и хеш публичных имён. Поля
bytes и text дают размер объекта и сумму размеров секций .text*.
Файлы environment.json двух этапов содержат в поле checked один и тот
же SHA-256 журнала проверок. В runs/times-*.csv записаны обе стоимости
в наносекундах, без линковки, хеши C и объекта и порядок в четвёрке.

[Пересчёт](build_report.py) выдаёт quartets.csv с 192 четвёрками
отдельно по emit_ns и unit_ns. В cells.csv медианы четырёх отношений
по блоку и серии, в orders.csv медианы шести по порядку. В overview.csv
cost — отношение медиан к stock, paired и to_targeted — медианы
отношений внутри четвёрок, size — наибольшее отношение .text* к stock.
В result.json build и size проверяют пороги сборки C и размера,
always_lower проверяет устойчивость снижения к targeted. Решения
даны по каждой задаче, сборщику и кандидату отдельно.

## Исполнение и совместное решение

Проверка из архива, без программных агентов и компиляции. Сохранить
tmp того же сеанса либо создать новую пустую папку. Для решения
[gates.py](gates.py) ещё раз вычисляет обе таблицы из исходных рядов,
не полагаясь на сохранённые сводки.

```bash
set -eo pipefail
tmp=$(mktemp -d)
python3 -BS check_gates.py
python3 -BS speed.py report checks timings "$tmp/performance"
diff -ru performance "$tmp/performance"
python3 -BS gates.py checks runs timings | cmp decision.json -
```

Для новой серии из предыдущего раздела нужны также [проверки](verified.jsonl)
и [протокол](TIME_PLAN.md). Журнал проверок — вход измерителя. Перед
первым измерением для нового выпуска сверить все 216 строк. При
несовпадении изучить расхождение, пропускать сверку нельзя.
Здесь tmp тот же, что в «Новая серия», с уже готовыми vectors, checks и runs.

```bash
set -eo pipefail
python3 -BS check_gates.py
python3 -BS speed.py check "$tmp/vectors" | cmp verified.jsonl -
taskset -c 0 python3 -BS speed.py measure "$tmp/vectors" "$tmp/checks" "$tmp/timings"
python3 -BS speed.py report "$tmp/checks" "$tmp/timings" "$tmp/performance"
python3 -BS gates.py "$tmp/checks" "$tmp/runs" "$tmp/timings"
```

## Объекты и короткий ввод

Нужны также GNU objdump на x86-64 и те же сборщики C для совпадения
SHA-256. В trace.jsonl отдельно указаны варианты, списки параметров
по значению и цели вызовов для обоих символов. Сводку из готового
журнала можно проверить без objdump последней командой.

```bash
set -eo pipefail
tmp=$(mktemp -d)
ulimit -c 0
python3 -BS build_cost.py restore "$tmp/c" checks
python3 -BS edge.py | cmp edge.txt -
python3 -BS trace_calls.py "$tmp/c" checks | cmp trace.jsonl -
python3 -BS trace_count.py checks trace.jsonl | cmp sites.txt -
```
