# B5. Выпуск разбора с полями результатов

26 декабря 2026 года по UTC. После [проверки целей](RESULT_FIELDS.md), [план](RESULT_FIELDS_PLAN.md) `4efa631`. Две цепочки с собственным стартовым генератором, затем две со стартовым генератором от другого компилятора. **Все четыре воспроизвели установленный parser.c побайтово.** На проверенном шаге выпуска C из собранного модуля достаточно [комплекта B4](KIT.md) с Bash и системными утилитами.

## Что удалось воспроизвести

1. Python собирает единый текст расширенного разбора из исходных фрагментов, включая планирование вызовов. Установка result_host.py служит контрольным путём. Для двух свежих комплектов первый генератор построен с помощью Python и соответствующего компилятора C.
2. GCC повторно собирает комплект из начального генератора Clang. Clang повторно собирает комплект из начального генератора GCC. Здесь начальный генератор берётся из свежего комплекта. Внутри каждой цепочки build_b4.sh сверяет тела C трёх поколений и исполняемые файлы второго и третьего. Для одного и того же конечного компилятора совпали emit и SHA256SUMS независимо от исходной цепочки.
3. Для каждого комплекта проверены контрольные суммы и выполнен выпуск одного и того же модуля через c11.sh. При нулевой ёмкости каждый вернул 2, пустой stdout и одинаковую диагностику B4_EMIT с причиной generation. Для отдельной проверки таблиц использованы две исходные сборки через --kits. Протоколы без первых двух строк с размерами и хешами C совпали с [протоколом](diagnostic-results/result-fields.txt) до строки order. Проверены обычные сборки и ASan/UBSan.

| Артефакт | SHA-256 |
|---|---|
| Модуль разбора, 64 646 байт | `dcbd5679366e2194bf8142f669395ec42ecaa6da4e37f4e9300d46e21048186c` |
| Полный parser.c, 181 006 байт | `e87a705ef5968d86c8fbb43317f55f7b029f4f0a495ea2c15ef16c1237fb1c79` |
| Генератор GCC | `2d00fbaf7010dd0ae4eded735a77cd356a92b08037bacbeb9976925d70416e14` |
| Генератор Clang | `b9163d5a57fa75e78805a4dc77edf1012e2432965537a12c6cca5e94877a0d96` |

В проверке таблиц компилировался также более короткий модуль до планирования вызовов. Для прежней версии получено 161 106 байт C, для новой 165 791. Эту пару нельзя сравнивать по размеру с полным parser.c. В [установке](result_host.py) остаются зависимость от Python, проверка ABI, системная сборка C и загрузка расширения. Тождество артефактов не устанавливает корректность любой программы.

## Повторение из compiler/bootstrap

Нужно то же окружение, что для [сверки сборок](RESULT_FIELDS.md). Использовать только собственные доверенные комплекты, так как команда --seed запускает переданный файл.

```bash
set -euo pipefail
out=$(mktemp -d)
echo "results in $out"
python3 -S -c 'import result_cli, sys; sys.stdout.write(result_cli.module())' > "$out/result.nova"
python3 -S result_host.py "$out/host"
for cc in gcc clang; do
    bash build_b4.sh --cc "$cc" "$out/$cc"
done
for cc in gcc clang; do
    other=gcc
    if [ "$cc" = gcc ]; then other=clang; fi
    bash build_b4.sh --cc "$cc" --seed "$out/$other/emit" "$out/$cc-cross"
    cmp "$out/$cc/emit" "$out/$cc-cross/emit"
    cmp "$out/$cc/SHA256SUMS" "$out/$cc-cross/SHA256SUMS"
    for kit in "$cc" "$cc-cross"; do
        (cd "$out/$kit" && sha256sum --strict -c SHA256SUMS)
        bash "$out/$kit/c11.sh" --diagnostics=json < "$out/result.nova" > "$out/$kit.c"
        cmp "$out/host/parser.c" "$out/$kit.c"
        status=0
        bash "$out/$kit/c11.sh" --diagnostics=json --capacity=0 < "$out/result.nova" \
            > "$out/$kit.raw" 2> "$out/$kit.err" || status=$?
        test "$status" = 2 && test ! -s "$out/$kit.raw" && test -s "$out/$kit.err" || exit 1
        cmp "$out/gcc.err" "$out/$kit.err"
    done
done
cat "$out/gcc.err"
(cd "$out" && wc -c result.nova gcc.c && sha256sum result.nova gcc.c gcc/emit clang/emit)
for mode in regular sanitize; do
    args=()
    if [ "$mode" = sanitize ]; then args=(--sanitize); fi
    python3 -S result_fields.py --kits "$out/gcc" "$out/clang" "${args[@]}" > "$out/$mode.probes"
    grep '^C ' "$out/$mode.probes"
    tail -n +3 "$out/$mode.probes" | cmp - <(sed '$d' diagnostic-results/result-fields.txt)
done
```
