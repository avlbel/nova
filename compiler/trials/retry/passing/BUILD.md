# Повторение серии передачи по адресу

Из compiler/trials/retry/passing. Linux x86-64 с GNU Binutils, Python
3.10+ без -O, GNU diff и patch. Нужны предыдущие журналы Wallet из
репозитория. [Стенд](run.py) использует неизменённые планировщик и
подсчёт [серий с ограничением глубины](../limited/BUILD.md) с подстановкой
внутри одного процесса только на время вызова. Передаются имена режимов,
зёрна, место данных, функции генерации и сравнения. Проверки хешей и
предыдущих реализаций сохранены.

## Сохранённые данные

```bash
set -eo pipefail
tmp=$(mktemp -d)
python3 -BS run.py restore "$tmp/src" checks
python3 -BS check_passing.py | cmp audit.tsv -
python3 -BS verify_trace.py trace.jsonl checks | cmp sites.tsv -
python3 -BS run.py compile-report checks runs "$tmp/score"
diff -ru score "$tmp/score"
python3 -BS run.py runtime-report checks timings "$tmp/performance"
diff -ru performance "$tmp/performance"
python3 -BS run.py gates checks runs timings | cmp decision.json -
python3 -BS external/verify_time.py -v
python3 -BS external/time_controls.py --runs external/runs --out "$tmp/external"
diff -ru external/score "$tmp/external"
```

[Трасса](TRACE.md) описывает ограничения восстановления мест вызовов.
При повторе после изменений генератора или смены инструментов исходники
могут разойтись с хешами [старой выдачи](checks/checked.jsonl).
В этом случае сравнивать отдельно. Сохранить исходную версию репозитория.

## Новая серия

В [условиях #398](../limited/BUILD.md), для совпадения объектов GCC
14.2 и Clang 19.1.7 с той же архитектурой. Установить ASan и UBSan
для обоих сборщиков. При отдельной установке Clang задать каталог
с include и lib в CLANG_SAN_RESOURCE. Для внешнего контроля также
нужны [дистрибутивы и дополнительные инструменты](external/METHOD.md).
Работать в новом каталоге tmp, использовать совместимые исторические
векторы или восстановить их первой командой генерации. Для измерений
требуется свободный CPU 0.

```bash
set -eo pipefail
ulimit -c 0
tmp=$(mktemp -d)
python3 -BS ../vectors.py --new "$tmp/vectors" | cmp ../vectors.json -
python3 -BS regress.py | cmp regress.txt -
python3 -BS mixed.py | cmp mixed.txt -
python3 -BS run.py edge | cmp edge.txt -
python3 -BS run.py check "$tmp/vectors" | cmp verified.jsonl -
python3 -BS run.py prepare "$tmp/vectors" "$tmp/c" "$tmp/checks"
cmp "$tmp/checks/checked.jsonl" checks/checked.jsonl
python3 -BS trace.py "$tmp/c" "$tmp/checks" | cmp trace.jsonl -
python3 -BS external/other.py "$tmp/vectors" | cmp external/checked.jsonl -
taskset -c 0 python3 -BS run.py cost "$tmp/c" "$tmp/checks" "$tmp/runs"
taskset -c 0 python3 -BS run.py measure "$tmp/vectors" "$tmp/checks" "$tmp/timings"
python3 -BS run.py compile-report "$tmp/checks" "$tmp/runs" "$tmp/score"
python3 -BS run.py runtime-report "$tmp/checks" "$tmp/timings" "$tmp/performance"
python3 -BS run.py gates "$tmp/checks" "$tmp/runs" "$tmp/timings"
taskset -c 0 python3 -BS external/time_controls.py --measure "$tmp/vectors" --runs "$tmp/other"
python3 -BS external/time_controls.py --main "$tmp/timings" --runs "$tmp/other" --out "$tmp/external"
```

Внешнее сравнение использует отпечатки проверенных объектов в checks.
Оно возможно после совпадения нового журнала с сохранённым. Прошедшие
проверку файлы записываются с командами --out. Новое время может
отличаться, его нельзя подставлять в прежние сводки частично.
