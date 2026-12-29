# Повторение двух расчётов Queue

Из compiler/trials/retry/branches. Python 3.10+ без оптимизации,
GNU diff и patch, tiktoken с доступным o200k_base. Не назначать новым
агентам уже опубликованное задание как независимую проверку переноса.

## Из сохранённых данных без запуска компиляторов C

```bash
set -eo pipefail
tmp=$(mktemp -d)
python3 -BS lock.py
python3 -BS replica.py verify
python3 -BS verify_variant.py -v
python3 -B outcome.py checks runs "$tmp/score" --unblinded q13
python3 -B replica.py score repeat/checks repeat/runs "$tmp/second"
diff -ru score "$tmp/score"
diff -ru repeat/score "$tmp/second"
python3 -B breakdown.py . | cmp summary.txt -
python3 -B breakdown.py repeat | cmp repeat/summary.txt -
```

[Первая фиксация](locked.json) связывает участников с режимами, команды,
данные задачи, ответы и основные файлы кода. [Вторая](repeat/locked.json)
добавляет новый протокол приглашения, назначения и расчёт outcome.
Команды lock и verify обязательны перед расчётом. Изоляция средствами
инструкции. Наличие доступа к другим файлам из общих сеансов и факт
нарушения в [первой серии](DISCLOSURE.md) нельзя определить по ответам
одного терминала. Список нарушений передаётся вручную. Для второй серии
он пуст. Суммы дополнительных расходов в [первой](live/responses.json)
и [второй](repeat/live/responses.json) сериях приняты на доверии.
Оставшиеся приглашения, команды, ответы, сборки и суммы пересчитываются.

[Пересчёт](outcome.py) читает журналы, сверяет тексты и результат каждого
патча, стоимость и вывод компилятора, допуски, расписание, результаты
прогревов и пар, затем строит таблицы. В people одна строка на человека,
main и second означают худшую из четырёх медиан к direct и к slots.
В prices строка drop=-1 соответствует всем назначениям. Остальные строки
исключают блок, сразу по три пары. В result.json в массивах savings
сначала идут все назначения, потом шесть исключений. Поле omitted_pairs
содержит номера мест с нарушением. В чувствительности исключаются
и они, и их напарники. [Дополнительная сводка](breakdown.py) не меняет
пороги. Цена без extra и разбиение вклада по блокам — последующий анализ.

## Проверки и новые измерения

Для повторения нужен Linux x86-64 с CPU 0 в маске разрешённых ядер,
GCC с санитайзерами и компиляторы из [предыдущего опыта](../README.md),
включая [настройку Zed](../zed/queue/README.md). См. также
[проверку версий](UPSTREAM.md). Ожидается совпадение бинарных файлов
контролей с зафиксированными в прошлых сериях на этой машине.
Не переносить цифры на другие версии инструментов. При расхождении
сначала повторить приёмку и проверить причину. Для Blood требуется
git в каталоге временного пакета. Включение ASan и UBSan проверяется
по ссылкам объекта, режим выпуска замеряется отдельно. Во время
измерений не запускать другую нагрузку.

```bash
set -eo pipefail
tmp=$(mktemp -d)
ulimit -c 0
python3 -BS lock.py
python3 -BS replica.py verify
python3 -BS ../vectors.py --new "$tmp/vectors" | cmp ../vectors.json -
python3 -B references.py "$tmp/vectors" | cmp references.jsonl -
python3 -B issue.py "$tmp/vectors" "$tmp/cq"
python3 -B replica.py audit "$tmp/vectors" "$tmp/cr"
diff -ru checks "$tmp/cq"
diff -ru repeat/checks "$tmp/cr"
taskset -c 0 python3 -B native.py "$tmp/vectors" "$tmp/cq" "$tmp/mq"
python3 -B outcome.py "$tmp/cq" "$tmp/mq" "$tmp/sq" --unblinded q13
taskset -c 0 python3 -B replica.py measure "$tmp/vectors" "$tmp/cr" "$tmp/mr"
python3 -B replica.py score "$tmp/cr" "$tmp/mr" "$tmp/sr"
```

[Проверка эталонов](references.py) сопоставляет SHA-256 и ответы на четырёх
входах. [Новые сборки](native.py) в каждой серии сверяются по SHA-256
с теми же эталонами. По каждому зерну в runs хранятся полные результаты
сборок и прогревов, все сырые пары в порядке исполнения. Пары с равным
ELF Nova сгруппированы только внутри блока, зерна, входа и конкретного
C. Для Zed в unit_ns входят выпуск библиотеки и сборка адаптера. Команды
сборки и фазы различаются у разных языков. Размер ELF зависит в том числе
от рантайма и способа линковки.
