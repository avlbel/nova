# Повторение проверки префикса B4

После этого этапа выполнена [установка проверки границы](FRONT_INSTALL.md).
Для точного повтора исторических команд ниже взять дерево b5d93d55.

Из compiler/bootstrap в Linux x86-64 с Python 3.10+ без -O и полным
клоном с историей. Команды для доверенного локального кода. Обычный
путь установки [остаётся отдельным](DUAL_INSTALL.md).

## Сохранённые результаты

Для проверки матрицы нужны Bash и стандартные утилиты Linux.
Для цены команд нужна доступная история коммитов. Нативные сборки
не выполняются.

```bash
set -eo pipefail
python3 -BS front_audit.py
python3 -BS front_edge.py | cmp front-order/edge.txt -
python3 -BS front_matrix.py | cmp front-order/matrix.txt -
python3 -BS front_cost.py | cmp front-order/price.txt -
```

[Проверка](front_audit.py) сопоставляет входы с прежней сеткой,
ответами Python и разметкой. В [уточнении](front_edge.py) отдельно
разобраны остаточные ошибки с совпадающими и различающимися местами
и категориями. Файлы stock.json и prefix.json хранят для каждого случая
группу, метку, SHA-256 исходника, ответ, при допуске размер и SHA-256
тела C, а для двойных ошибок ещё и две записи с индексом функции и
полуоткрытым интервалом байтов. В price.txt отражены и провалы групп.
Для индивидуальных строк использовать `python3 -BS front_cost.py --details`.

## Выпуск из исходников

Для сверки хешей нужны те же версии GCC 14.2 и Clang 19.1.7 и совместимое
окружение. В отдельном каталоге создать доверенный начальный owner с
--array-shrink и --with-series либо взять уже выпущенный #397. Входной
SHA-256 проверяется. [Стенд](front_stage.py) пересобирает эталон
и опытный вариант от общего seed. Рядом с каждым комплектом создаётся
дополнительный наблюдатель *-trace. Он не используется при замере.

```bash
set -eo pipefail
ulimit -c 0
tmp=$(mktemp -d)
bash build_b4.sh --profile owner --cc gcc --with-series --array-shrink "$tmp/seed"
python3 -BS front_stage.py "$tmp/seed/emit" "$tmp/old" stock --jobs 2
python3 -BS front_stage.py "$tmp/seed/emit" "$tmp/new" prefix --jobs 2
python3 -BS front_audit.py --kits "$tmp/old" "$tmp/new" --out "$tmp/results"
for name in stock prefix; do cmp "front-order/$name.json" "$tmp/results/$name.json"; done
python3 -BS front_edge.py --kits "$tmp/old" "$tmp/new" --new "$tmp/edge.json" | cmp front-order/edge.txt -
cmp front-order/edge.json "$tmp/edge.json"
```

## Матрица и архивы

Сохранить tmp из предыдущего раздела. Нужны заголовки и библиотеки
ASan и UBSan обоих сборщиков. При отдельном каталоге ресурсов Clang
задать CLANG_SAN_RESOURCE. В матрице испытаны состояния с --with-series.
Для контрольного counter без --array-shrink на том же выпуске #397
используется ещё один исходный комплект. Скрипты сверяют его с
отпечатками установки до запуска команд архива.

```bash
python3 -BS front_marker.py "$tmp/old" "$tmp/new" | cmp front-order/marker.txt -
python3 -BS front_san.py "$tmp/new" | cmp front-order/san.txt -
python3 -BS front_matrix.py --stock "$tmp/old" --new "$tmp/kits" --jobs 3
for name in plain shrink; do cmp "front-order/$name.json" "$tmp/kits/$name.json"; done
python3 -BS front_matrix.py --replay "$tmp/kits" | cmp front-order/matrix.txt -
python3 -BS loan_archive.py "$tmp/old/owner-gcc" "$tmp/new/owner-gcc" | cmp loan-action/archive.txt -
bash build_b4.sh --profile counter --cc gcc --with-series --seed "$tmp/seed/emit" "$tmp/counter"
python3 -BS front_counter.py "$tmp/counter" "$tmp/kits/B-plain/counter-gcc" | cmp front-order/counter.txt -
```

## Новая цена команд

Нужны чистая ревизия с исходниками этого опыта, GCC, доступный CPU 0
и отсутствие других работ во время измерения. Указать пути к старому
и пробному комплектам из первого раздела сборки. Папка назначения
не должна существовать. Исторические журналы не заменять.

```bash
taskset -c 0 python3 -BS front_cost.py --kits "$tmp/old" "$tmp/new" --new "$tmp/timing"
python3 -BS front_cost.py --parent "$tmp/timing" --details
```
