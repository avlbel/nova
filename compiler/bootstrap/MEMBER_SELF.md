# B4. Чтение собственного модуля в профиле --members

25 декабря 2026 года по UTC. Дополнительная проверка `2f3981a`. Вход — полный текст модуля разбора с планированием вызовов, который собирает [whole_host.py](whole_host.py) для --members. Три компилятора прочитали один и тот же файл. Штатный Python и обе отдельные установки с расширениями GCC и Clang выдали попарно одинаковые результаты в каждом режиме.

| Команда | Обычная сборка, байт | С --opt-ir, байт |
|---|---:|---:|
| --library --emit-c | 232458 | 230420 |
| --library --inspect | 18383 | 24823 |

[Контрольные суммы](diagnostic-results/member-self.txt). Это проверка содержимого вывода, размеры не характеризуют время работы. Все три команды используют Python на последующих этапах. Здесь не проверяли самосборку автономного компилятора из полученного C.

Дополнительно две частные установки по очереди выступили источниками C для стенда [локальных копий](COPY_FIELDS.md). В каждом режиме проверено совпадение C между установками. После компиляции этого C через GCC и Clang совпал весь протокол, включая рабочие лимиты и первую ошибку. Это другой путь генерации, чем в build_b4.sh. Временный c11.sh нужен для передачи исходника через тот же интерфейс. Каждый каталог используется последовательно.

## Повторение из compiler/bootstrap

Команды Bash для [окружения --members](MEMBER_INSTALL.md). Первые две строки вывода — пути новых установок, остальные восемь сверяются с протоколом.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S -c 'import member_patch,order_check;print(member_patch.ordered(order_check.program()),end="")' > "$out/ordered.nova"
for cc in gcc clang; do
    python3 -S emit_host.py "$out/$cc" --cc "$cc" --members
    cat > "$out/$cc/c11.sh" <<'SH'
set -euo pipefail
cd "$(dirname "$0")"
cat > input.nova
flags=()
if [[ $mode == ir ]]; then flags+=(--opt-ir); fi
python3 -S nova01.py --library --emit-c "${flags[@]}" "$@" input.nova
SH
done
for mode in plain ir; do
    export mode
    flags=()
    if [[ $mode == ir ]]; then flags+=(--opt-ir); fi
    for cmd in --emit-c --inspect; do
        for cli in .. "$out/gcc" "$out/clang"; do
            python3 -S "$cli/nova01.py" --library "$cmd" "${flags[@]}" "$out/ordered.nova" > "$out/answer"
            test -s "$out/answer"
            if [[ $cli == .. ]]; then
                cp "$out/answer" "$out/ref"
                echo "$mode $cmd $(wc -c < "$out/ref") $(sha256sum "$out/ref" | cut -d' ' -f1)"
            else
                cmp "$out/ref" "$out/answer"
            fi
        done
    done
    python3 -S copy_fields.py --kits "$out/gcc" "$out/clang" > "$out/$mode"
    head -2 "$out/$mode"
    tail -n +3 "$out/$mode" | cmp - diagnostic-results/copy-fields.txt
done
```
