# Установка пакетной проверки вместе с компилятором B4

Для текущей проверки после изменения диагностики используйте
[обновлённые эталоны](CHECK_SPLIT_INSTALL.md#проверка-прежних-вариантов).
Сравнения с исходными хешами ниже относятся к указанной в отчёте
исторической версии.

27 декабря 2026 года по UTC. После [#325](https://github.com/avlbel/nova/pull/325)
база `de29814`. [План](SERIES_INSTALL_PLAN.md) `f661f18`, реализация
`fb4f487`, [протокол установки](diagnostic-results/series-install.txt) `2e1be57`.
[План замеров](SERIES_INSTALLED_PLAN.md) `84656da`, измеритель `0550d3a`,
данные `2e0d424`.

**Для проверки нескольких независимых библиотек профиля B4 теперь достаточно
установить расширенный комплект с --with-series.** На 16 коротких файлах одна
команда check-series заняла 7,64–7,82% времени отдельных запусков check.
Для одного файла предпочтителен check. Комплект по умолчанию и Python CLI
не изменились.

В [сверке на 183 модулях](../trials/recheck/README.md#возврат-к-первому-комплекту-без-начальной-сборки-python)
из опытов с агентами сравнивались команды check-series, check и выпуск C11.
Установки из готового emit GCC → Clang → GCC восстановили исходный owner
побайтно. Программы обоих генераторов проверены на 1 499 136 значениях.

## Применение

Из compiler/bootstrap в Linux x86-64 с [инструментами B4](B4_PROFILES.md).
Подходят owner и counter с GCC и Clang. Без --seed для начального этапа нужен
Python. При повторной сборке указать доверенный emit, исходники Nova и
утилиты сборки по-прежнему нужны.

```bash
set -euo pipefail
out=$(mktemp -d)
bash build_b4.sh --profile owner --with-series --cc gcc "$out/kit"
(cd "$out/kit" && sha256sum --strict --check SHA256SUMS)
"$out/kit/check-series" ../versus_c/integration/sensor.nova ../versus_c/stream/work.nova
bash build_b4.sh --seed "$out/kit/emit" --profile owner --with-series --cc gcc "$out/again"
diff -qr "$out/kit" "$out/again"
```

Команда принимает от 1 до 16 путей. Каждый файл до 131 072 байт проверяется
отдельно. На приведённом вызове ожидаются две строки с нулями.
**Для общего успеха требовать код завершения 0, пустой stderr и ровно
по одной строке 0 на каждый путь.** Единица означает ошибку доступа, объект
JSON — отказ профиля с полной диагностикой. Такой отказ не делает код
завершения ненулевым. Сопоставлять по порядку, без сортировки. При
некорректном числе путей или ошибке вывода результат целиком непригоден.
См. [формат и цену текста](SERIES_REPLY.md) и [ограничения](NATIVE_CHECK.md).

## Что встроено

[Сборщик](build_b4.sh) разрешает ключ только с расширенным профилем.
[Последняя стадия](variant_chain.sh) проверяет совпадение исходников поколений
и исполняемых генераторов, собирает check и из того же C для проверки —
check-series с локальными отображениями и коротким ответом. Имя добавлено
в SHA256SUMS до публикации каталога. Дополнительной генерации C и нового
запуска Python для этой команды нет. Ввод, форматирование и управление
отображениями остаются на C. Проверка языка в пределах B4 выполняется кодом
из Nova. Семантика совпадает с [отдельной сборкой](SERIES_CHECK.md) с
ключами --local --brief. Профиль base пакет не предоставляет.

[Проверка](series_install.py) подтвердила исходные шесть комплектов и
четыре с новым ключом. У каждого расширенного варианта все прежние файлы
сохранены, к манифесту добавлена одна строка. Новый бинарник совпал с
[проверенным ранее](diagnostic-results/series-combined.txt). Выполнены 16
повторных сборок с emit из base и выбранного профиля обеих цепочек C,
при PATH без Python и Git. После перемещения совпали байты и права исполнения.
В частной копии выявлена подмена бинарника. Проверены занятое имя, висячая
ссылка, некорректные флаги, пустой и неуспешный seed, поздняя ошибка
C-компилятора. Нет частичной установки. Манифест проверяет целостность при
доверенном эталоне, не устанавливает происхождение компилятора. На четырёх
установках совпали [200 575 решений](diagnostic-results/series-replay.txt)
и [токены на 141 файле](diagnostic-results/series-reply-tokens.txt).
[Регрессия](../test_bootstrap_install_series01.py) до изменения получала
отказ на новый флаг.

## Время и память после установки

Две независимые серии по 90 880 процессов. Роли single и series — одиночный
check и старый пакет с полным выводом. local и local2 — установленный
check-series и его повтор. Отдельно проверены манифесты и равенство
одиночных check. Условия [исходного опыта](SERIES_LOCAL.md) сохранены.
Время от fork до wait4. Диапазон медиан четырёх бинарников в двух сериях.
Отношения внутри соседних групп до медианы. Пик последовательности —
максимум среди отдельных процессов. Для крупных входов дополнительно взяты
все 24 порядка.

| Список | По одному, мс | Установка, мс | Установка / прежний пакет | RSS по одному, КиБ | RSS прежний | RSS установка |
|---|---:|---:|---:|---:|---:|---:|
| Один короткий | 0,584–0,591 | 0,612–0,622 | 0,975–0,991 | 512 | 640 | 640 |
| 16 коротких | 9,579–9,683 | 0,734–0,755 | 0,968–1,000 | 512 | 640 | 640–704 |
| 16 смешанных | 9,811–9,989 | 0,821–0,847 | 0,996–1,019 | 768 | 768 | 768 |
| 24 перестановки | 11,260–13,231 | 9,041–11,505 | 0,800–0,919 | 4096 | 6900–10744 | 4096–4304 |
| 16 копий генератора | 57,773–67,719 | 45,689–56,440 | 0,937–0,976 | 4096 | 11044–11052 | 4200–4208 |

На одном файле проигрыш 3,48–6,45% относительно check. На 16 коротких
медианы пика достигают 704 КиБ вместо 512 у check, хотя на крупных списках
различие с отдельными процессами по медиане не превышает 5,08%. Наибольшее
наблюдение на перестановках 4312 КиБ. Время внешнего инструмента и вероятность
успешной правки агентом остаются отдельными вопросами. Нет оснований
распространять результат на объединение модулей, произвольную длину списка
или полную проверку Nova 0.1.

[Строки 1](series-installed/first/raw.csv) и [2](series-installed/second/raw.csv),
[установки 1](series-installed/first/manifest.json) и [2](series-installed/second/manifest.json),
[отчёт](series-installed/report.txt), [пересчёт](series-installed/review.txt),
[контроль повреждений](series-installed/controls.txt).

## Проверка и повтор

Без новых измерений из compiler/bootstrap с Python 3.12 и историей Git.
Для прежнего отчёта заменить d на series-local.

```bash
set -euo pipefail
d=series-installed
python3 -S series_local.py "$d" | cmp - "$d/report.txt"
python3 -S series_local_review.py "$d" < "$d/report.txt" | cmp - "$d/review.txt"
python3 -S series_local_controls.py "$d" | cmp - "$d/controls.txt"
```

Для полной приёмки нужны закреплённые версии компиляторов,
tiktoken 0.14.0 и обе кодировки. Измерять отдельно на незанятом CPU 0 в
чистой ревизии без изменений настроек распределителя.

```bash
set -euo pipefail
out=$(mktemp -d)
mkdir "$out/kits" "$out/installed" "$out/wire"
for cc in gcc clang; do
    for p in base owner counter; do
        t=$p-$cc
        bash build_b4.sh --cc "$cc" --profile "$p" "$out/kits/$t"
        if [[ $p == base ]]; then continue; fi
        k="$out/installed/$t"
        bash build_b4.sh --with-series --cc "$cc" --profile "$p" "$k"
        ln -s "$k/check-series" "$out/wire/$t"
        bash build_series_check.sh --local --cc "$cc" "$out/kits/$t" "$out/full-$t"
        python3 series_reply_tokens.py "$k" "$out/full-$t" --brief "$k/check-series" | cmp - diagnostic-results/series-reply-tokens.txt
    done
done
bash profile_install.sh "$out/kits" | cmp - diagnostic-results/profile-install.txt
python3 -S series_install.py "$out/kits" "$out/installed" | cmp - diagnostic-results/series-install.txt
python3 -S series_replay.py --brief "$out/wire" | cmp - diagnostic-results/series-replay.txt
d=$(mktemp -d)
for s in first second; do
    taskset -c 0 python3 -S series_local.py "$d" --installed --run "$s"
done
python3 -S series_local.py "$d" > "$d/report.txt"
python3 -S series_local_review.py "$d" < "$d/report.txt"
```

## Сверка после D137

На `7ece1e5` после интеграции [двух массивов](../versus_c/llvm01/PAIR.md)
в штатный LLVM пересобраны owner и counter с GCC и Clang. Каждый совпал
с соответствующим комплектом этого опыта. В срезе уже 142 исходника
.nova. В каждом профиле 42 приняты, 100 отвергнуты. Проверены 506 групп
на комплект, включая [новый пример](../versus_c/llvm01/pair.nova).
Во всех случаях ответы check-series совпали с одиночными по порядку,
включая диагностические объекты. Подсчёт токенов выше остаётся на срезе
из 141 файла. Для сверки ответов из compiler/bootstrap на 142 файлах
задать KIT равным пути к новому комплекту.

```bash
python3 -S - "$KIT" <<'PY'
from series_reply import project, encoded, expand
from pathlib import Path
import subprocess as sp
import sys

kit = Path(sys.argv[1]).resolve()
root = Path.cwd().parents[1]
paths = sp.check_output(["git", "ls-files", "-z", "--", "*.nova"], cwd=root).decode().split("\0")[:-1]
assert len(paths) == 142
rows = {}
for path in paths:
    p = sp.run([kit/"check"], input=(root/path).read_bytes(), capture_output=True, timeout=10)
    assert p.returncode in (0, 2) and not p.stdout and bool(p.returncode) == bool(p.stderr)
    rows[path] = (p.returncode, p.stderr)
assert sum(x[0] == 0 for x in rows.values()) == 42
for seq in (paths, paths[::-1]):
    for width in (1, 2, 7, 15, 16):
        for k in range(0, len(seq), width):
            group = seq[k:k+width]
            wanted = [rows[x] for x in group]
            p = sp.run([kit/"check-series", *group], cwd=root, capture_output=True, timeout=15)
            assert not p.returncode and not p.stderr and p.stdout == project(wanted)
            assert expand(p.stdout, len(group), 0) == b"".join(encoded(*r) for r in wanted)
PY
```
