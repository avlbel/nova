# B4. Координата конфликта заимствований в общей проверке

29 декабря 2026 года по UTC. После #384 (3a5a07b2).
[Условия](LOAN_INSTALL_PLAN.md) b8acf34b, общий код 5ec8e3b1,
проверки 7ab3359a, данные 12c479ab. Linux x86-64, GCC 14.2, Clang 19.1.7,
Python 3.12.14. Стандартный фронтенд Nova 0.1 на Python не менялся.

После пересборки комплекта B4 на Nova метод и аргумент сравниваются
по порядку обращений в выражении. Например, в
`x.remove(take(&mut y, y[bump(&mut x)]))` раньше отмечалось имя
`y` перед скобкой индекса. Чтобы прочитать элемент, сначала нужно
вычислить индекс. Внутри него уже есть конфликт у `&mut x` с
получателем метода. Теперь сообщение указывает на `&`.
Меняются только pos и span у части отказов B4_BORROW. Код возврата,
состав полей, время жизни займов и условия допуска прежние. Старые
комплекты остаются со старой диагностикой.

В [scalar.nova](scalar.nova) поиск возвращает номер действия плюс
один. Для базы массива запоминается узел индекса. При просмотре
до первого кандидата учитываются более ранние действия внутри
индекса. Для явного исключительного займа при уже общем доступе
достаточно узла оператора, включая проверку до подготовки info.
В [locals.nova](locals.nova) проверка преобразует номер действия
в номер лексемы при записи ответа kind 15. Временная копия и
дублирующая реализация исключены из текущей сборки. Оба модуля
побайтно сверены с результатом [прежней подстановки](LOAN_ACTION.md).
За границей опыта остаются новый порядок обхода сторон присваивания,
разрешение вложенных методов и полнота диагностики Python.

## Корректность и границы

* До переноса [тест на общих исходниках](../test_bootstrap_loan_action01.py)
  показал пять неверных мест, включая 6:24 вместо 6:23 для поля.
  После переноса все пять примеров и правильное завершение займа
  прошли. Добавлены отдельные случаи ошибок слева, справа, с обеих
  сторон присваивания и при неверном типе или неизвестном имени.
* [Проверены](loan_archive.py) 200575 старых ответов, включая
  5829 допусков. Совпали полные строки пакетных ответов, шесть
  контрольных сумм и C для 2177 разных принятых текстов. Отдельно
  [совпали](loan-action/archive.txt) 145 ответов на модулях проекта
  и C для всех 47 допусков. Повторены [четыре старые проверки](loan-action/historical.txt)
  на 242, 764, 31 и 71 входе.
* [Повтор поиска](loan-action/search.txt) на 7620 текстах с зерном
  28221 сохранил 800 точных мест и дал ещё 165 из 1001 конфликтов
  обоих компиляторов. Все [36 оставшихся](loan-action/residual.jsonl)
  и 13 изменений при другом классе ошибки в Python совпали с опытом.
* Для owner GCC с обычными фазами и owner Clang с раздельными фазами
  через [loan_san.py](loan_san.py) проверены check, check-series и emit
  с ASan, UBSan и поиском утечек. Повторены граничные примеры и 271
  вход расширенного набора. При инструментировании эти команды
  собираются отдельно, время не измерялось.

### Смешанные ошибки

Дополнительно к условиям приёмки [сетка](loan_mixed.py) из 637 текстов
с кириллицей, CRLF и табуляцией отдельно перебирает стороны
присваивания, индексы и методы в аргументе. Сетка выбрана после
основного эксперимента. Это поиск границ, по ней нельзя оценить долю
ошибок на типичных программах.

| Форма | Текстов | Оба сообщили о займе | Место совпало с Python до → после |
|---|---:|---:|---:|
| Присваивание | 169 | 61 | 28 → 41 |
| Индекс | 234 | 198 | 12 → 180 |
| Метод | 234 | 198 | 12 → 36 |

В [журнале](loan-install/mixed.txt) 549 B4_BORROW, 51 B4_PROFILE,
17 B4_CHECK и 20 допусков с одинаковым C. На 457 общих конфликтах
точных совпадений стало 257 вместо 52, прежних совпадений не потеряно.
Из 329 сменившихся координат 124 всё ещё не совпадают. В 92 других
случаях B4_BORROW Python указывает ошибку типа или имени. В 52 из
них место B4 изменилось. Класс B4 и сторона присваивания сохранены.
Повтор на другой цепочке сборки дал тот же журнал. Одинаковые A/A
и обратный порядок B/A не проходят итоговую проверку счётчиков.

B4 сначала проверяет место слева, Python начинает с правой части.
Вложенный вызов метода массива не поддержан как обычное выражение.
Для следующего опыта отдельно проверить время действия займа его
получателя. Перемещать уже установленную ошибку только при доказанном
порядке предшествующих действий. Ввести строгий запрет на сдвиг
координат B4 при другом классе ошибки Python, сохранить все совпадения
этой сетки и старых выборок.

## Выпуск и размер

Прежние комплекты A от 3a5a07b2 проверены по [манифестам
до переноса](loan-action/kits.json). Получены две независимые цепочки.

1. Через доверенный emit A с соответствующим профилем, набором
   методов и компилятором C [выпущены](loan_install_refs.py) 64
   [эталона B](loan-install/refs.json) с пакетной командой. Сверены
   восемь обычных манифестов с измеренным частным вариантом.
   Для каждой конфигурации заново получены проверяющий и генератор.
   Выпуск C совпал при упаковке, зависимость байтов от выбора фаз
   проверяется отдельно для каждой команды.
2. Из [архива 5ec8e3b1](loan_install_archive.py) начаты две сборки
   через Python. Дальше использованы только полученные в этих
   цепочках emit B без Python в PATH. [Все 20 установок](loan-install/from-git.txt)
   воспроизвели эталонные файлы и права, включая перенос
   и две установки без серии. Охвачены 16 сочетаний профиля,
   компилятора C, методов и двух крайних наборов флагов фаз
   и упаковки. В шести случаях отдельно собрана пакетная команда.
   Проверены как правильные ответы, так и отказы без частичного C.

Размеры в байтах на тех же [вариантах с --array-shrink](array-change/matrix.json).
Дельты — минимум и максимум прироста в 32 сопоставимых комплектах,
включая варианты с одинаковыми бинарниками.

| Файл | Изменение, байт | Максимум после |
|---|---:|---:|
| check.nova | +893 | 100496 |
| generator.nova | +640…+776 | 124882 |
| check.c | +2942…+3014 | 267868 |
| generator.c | +3060…+3132 | 384767 |
| check | 0 | 114432 |
| check-series | 0 | 118856 |
| emit | 0…+4096 | 152128 |

Вне этой таблицы [генератор base](loan-action/sizes.txt) занимает
127557 байт, discard 128186. Для общей правки наименьший оставшийся
запас среди этих вариантов — 2886 байт при лимите 131072. Успешные
совпадения размеров файлов не заменяют проверки содержимого.
Увеличение C в таблице относится к самому компилятору. У принятых
пользовательских программ проверялся прежний выпуск C.

[Проверка целей полей](direct_sites.py) дала тот же журнал, что
и [предварительная проверка](LOAN_COST.md) в копии. Для генератора
1528 запросов к 960 местам, для local_check 1222 к 769. Сохранены
все 60 дополнительных целей профиля records. Обычный base и base
из доверенного прежнего комплекта совпали на GCC и Clang.
Повторены также сборки discard. Инструменты прежних исследований
остаются привязанными к их исходникам. Бинарные файлы в Git не входят.

[Полные проверки начального компилятора](profile_seed.py) выполнены для
[методов](loan-install/method-seed.txt), [литералов](loan-install/records-seed.txt)
и [прямых копий](loan-install/direct-seed.txt). Во всех трёх вариантах
повторно выпущены генератор и парсер, в том числе с ASan и UBSan.
Для каждого варианта и каждого конечного компилятора C совпали файлы
base при начале от обычного Python и от seed через GCC или Clang.
При нулевой вместимости подтверждён B4_EMIT без частичного C.
Суммарно 18 установок. Эти проверки включают отдельные шаги на Python.
Они не означают, что весь компилятор Nova уже написан на Nova.

Для повторения из compiler/bootstrap с теми же настройками
инструментации

```bash
set -euo pipefail
export ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1
python3 -BS profile_seed.py | cmp loan-install/method-seed.txt -
python3 -BS profile_seed.py --records | cmp loan-install/records-seed.txt -
python3 -BS profile_seed.py --direct-copies | cmp loan-install/direct-seed.txt -
```

## Независимый пересчёт

[Матрица](loan-install/matrix.json) сверена с эталонами
[проверяющим сценарием](loan_install.py). Для каждого профиля,
компилятора C и всех сочетаний пяти флагов установка выполнялась
через B без расширения массива. Сверялись байты по SHA256SUMS,
список файлов и права запуска. Для каждой установки проверены
все уточнённые координаты доступных методов, в том числе через
c11.sh, при наличии пакетной команды — чередования с успешными
ответами. Совпало 128 из 128 сочетаний, 64 разных манифеста.
Упаковка комментариев сохраняет результат. При повторном чтении
отвергнуты пропущенная и дублированная строка, подмена манифеста,
неизвестный флаг и искажения данных по всем десяти файлам в ячейке.

При [проверке отказов](array_install_fail.py) пройдены
[128 отказов и четыре восстановления](loan-install/refusals.txt).
Включены пропавший исходник, остановка seed, повреждение C или
исполняемого файла, подмена профиля, прерванная сборка и позднее
занятие назначения. При позднем конфликте чужой файл сохранён.
Стенд сверял тексты, переданные в seed, включая восстановление
позиций при упаковке.

Обычные комплекты A и B проверены на [6592 случаях с
повторами](LOAN_KITS.md). Совпали все 16 протоколов и отпечатки.
На независимой разметке верны 446 из 447 общих конфликтов с
--array-shrink и 374 из 375 без расширения. Единственное расхождение
в этой выборке связано с порядком присваивания. На известных 18
расхождениях исправления сохранились. Повторять [106496 запусков
для оценки стоимости](LOAN_COST.md) не требовалось. Все измерявшиеся
исполняемые файлы совпали. Время отказа и исправления агентом
в этих сериях не измерялось.

Дополнительно [полные проверки](loan-install/memory.txt) повторных
заимствований и записи в элементы. По 5000 случаев на каждый стенд
в четырёх вариантах, с GCC и Clang, с инструментацией и без неё.
Результаты в пределах стенда совпали, включая переполнение,
недопустимый индекс и границы UTF-8. В --places сохранён выпуск
47 функций разбора и 91 функции генератора.

Для повторения из compiler/bootstrap

```bash
set -euo pipefail
export ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1
{
    for prog in reborrow places; do
        for cc in gcc clang; do
            python3 -BS "${prog}_check.py" --cc "$cc"
            python3 -BS "${prog}_check.py" --cc "$cc" --sanitize
        done
    done
} | cmp loan-install/memory.txt -
```

## Повторение

Для полного исторического повтора, включая получение seed до
[изменения общей диагностики](DUAL_INSTALL.md), использовать дерево
eca4ba08 с историей Git. В текущей версии прежний сборщик сохранён
для частных стадий. При обычной сборке меняются хеши команд.

Быстрая сверка без установленных комплектов из compiler/bootstrap.
Для пересчёта измерений требуется клон с историей. Команда проверки
матрицы использует только файлы в репозитории.

```bash
python3 -BS loan_install.py
python3 -BS loan_cost.py --parent loan-cost --details
```

Для полной приёмки начать в корне клона. Нужны Bash, Linux x86-64,
GNU coreutils, GCC и Clang тех же версий. Собирать за пределами
репозитория. Доверять только проверенным исходникам и seed. При
другой цепочке сборки хеши могут не совпасть. Не обновлять эталоны
автоматически.

```bash
set -euo pipefail
tmp=$(mktemp -d)
git archive 3a5a07b2 'compiler/*.py' 'compiler/*.h' 'compiler/bootstrap/*.nova' \
    'compiler/bootstrap/*.sh' 'compiler/bootstrap/*.c' | tar -x -C "$tmp"
old="$tmp/compiler/bootstrap"
cd compiler/bootstrap
plain="$tmp/plain"
shrink="$tmp/shrink"
trial="$tmp/trial"
mkdir "$plain" "$shrink" "$trial"
for cc in gcc clang; do
    bash "$old/build_b4.sh" --cc "$cc" "$tmp/old-$cc"
    bash build_b4.sh --cc "$cc" "$tmp/base-$cc"
    bash build_discard.sh --cc "$cc" "$tmp/base-$cc" "$tmp/discard-$cc"
    bash build_b4.sh --cc "$cc" --seed "$tmp/old-$cc/emit" "$tmp/seed-$cc"
    diff -qr "$tmp/base-$cc" "$tmp/seed-$cc"
    for profile in owner counter; do
        flags=(--profile "$profile" --with-series --cc "$cc" --seed "$tmp/old-$cc/emit")
        bash "$old/build_b4.sh" "${flags[@]}" "$plain/$profile-$cc"
        bash "$old/build_b4.sh" "${flags[@]}" --array-shrink "$shrink/$profile-$cc"
    done
done
bash "$old/build_b4.sh" --cc clang --profile owner --with-series --array-shrink \
    --split-steps --split-check --pack-columns --seed "$tmp/old-clang/emit" \
    "$shrink/owner-clang-e1c1p1"
```

Далее в той же оболочке из compiler/bootstrap. При переносе комплекта
на другую машину проверять SHA256SUMS до использования.

```bash
python3 -BS loan_install_refs.py "$plain" "$shrink" "$trial" --jobs 3 > "$trial/refs.json"
cmp "$trial/refs.json" loan-install/refs.json
python3 -BS loan_install.py --trial "$trial" --build --jobs 2 > "$trial/matrix.json"
cmp "$trial/matrix.json" loan-install/matrix.json
python3 -BS loan_install.py --trial "$trial"
python3 -BS loan_install_archive.py "$trial" --revision 5ec8e3b1 | cmp loan-install/from-git.txt -
python3 -BS array_install_fail.py "$trial/B-plain" "$trial/B" --loan-refs "$trial/refs.json" \
    | cmp loan-install/refusals.txt -
python3 -BS loan_kits.py "$plain" "$shrink" "$trial" --reuse | cmp loan-action/kits.json -
```

Сверка диагностики, допуска, C и инструментированных сборок.
Для Clang при отдельной поставке рантайма санитайзеров требуется
CLANG_SAN_RESOURCE, см. [настройку среды](../../CLOUD.md).

```bash
a="$shrink/owner-gcc"
b="$trial/B/owner-gcc"
python3 -BS loan_archive.py "$a" "$b" | cmp loan-action/archive.txt -
python3 -BS loan_search.py "$a" "$b" | cmp loan-action/search.txt -
python3 -BS loan_residual.py "$a" "$b" | cmp loan-action/residual.jsonl -
python3 -BS loan_mixed.py "$a" "$b" | cmp loan-install/mixed.txt -
{
    python3 -BS historical_borrow.py "$b" --before "$a" --series
    python3 -BS nested_borrow.py "$b" --before "$a"
    python3 -BS nested_errors.py "$b"
    python3 -BS receiver_check.py "$b"
} | cmp loan-action/historical.txt -
python3 -BS loan_san.py . "$a" "$b" --cc gcc
a="$shrink/owner-clang-e1c1p1"
b="$trial/B/owner-clang-e1c1p1"
python3 -BS loan_mixed.py "$a" "$b" | cmp loan-install/mixed.txt -
python3 -BS loan_san.py . "$a" "$b" --cc clang --split
python3 -BS direct_sites.py
(cd .. && python3 -B -m unittest -v test_bootstrap_loan_action01 test_bootstrap_loan_oracle01 \
    test_bootstrap_profile_seed01 test_bootstrap_discard01)
```

## Пересчёт прежних серий

В [unify_cost.py](unify_cost.py) и [check_split_cost.py](check_split_cost.py)
на вход подаются в том числе исходники самого компилятора. После
переноса их размеры и содержимое изменились. При прямой подстановке
новых текстов архивные отпечатки не совпадают. Для повторения прежних
отчётов из корня клона извлечь старые исходники вместе с журналами
и сохранить доступ к объектам Git в отдельной подоболочке.

```bash
set -euo pipefail
tmp=$(mktemp -d)
git archive 3a5a07b2 'compiler/*.py' 'compiler/*.nova' 'compiler/*.h' \
  'compiler/bootstrap/*.sh' 'compiler/bootstrap/*.c' compiler/bootstrap/unify-cost \
  compiler/bootstrap/split-cost compiler/bootstrap/check-split-cost | tar -x -C "$tmp"
(
  export GIT_DIR=$(git rev-parse --absolute-git-dir)
  export GIT_WORK_TREE="$tmp"
  cd "$tmp/compiler/bootstrap"
  python3 -BS unify_cost.py --details
  python3 -BS unify_cost.py --split --details
  python3 -BS check_split_cost.py --parent check-split-cost --details
)
```

В более ранних исследованиях использовать ревизию, указанную
в соответствующем отчёте. Это относится также к сравнению
выпуска A с тогда ещё отдельной реализацией поддержки массивов.
