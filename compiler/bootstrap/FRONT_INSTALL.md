# B4. До какой привязки уточнять место конфликта

29 декабря 2026 года по UTC. После [#401](https://github.com/avlbel/nova/pull/401),
база b5d93d55, [критерии приёмки](FRONT_INSTALL_PLAN.md) e4399c7e,
реализация и проверки 4c85b679. В owner и counter обычная пересборка
включает [границу до конца функции](FRONT_ORDER.md). Для получателей
готового комплекта требуется заново выпустить весь комплект. У base
и discard никаких изменений. Новых ключей и правок Python-компилятора нет.

## Видимое изменение

В compiler/bootstrap с GCC и Python либо с доверенным начальным emit
по [руководству](B4_PROFILES.md). Для counter заменить owner на counter.

```bash
set -eu
tmp=$(mktemp -d)
bash build_b4.sh --profile owner --cc gcc --with-series "$tmp/kit"
cat > "$tmp/later.nova" <<'NOVA'
fn t(a:&mut Array<usize>,v:usize)->usize{return v}
fn f(x:&mut Array<usize>){
x[t(&mut x,0)]=t(&mut x,x.len)
}
fn a()->usize{return b()}
fn b()->usize{return 0}
NOVA
"$tmp/kit/check-series" "$tmp/later.nova"
```

Ответ после пересборки

```json
{"code":"B4_BORROW","reason":"overlap","pos":"3:25","span":[102,103]}
```

В #397 ответ указывал на 3:5 слева. Для проверки одного файла
`check` и `emit` получают текст на stdin, здесь возвращают 2,
диагностику пишут в stderr. Для серии важен ответ по каждому файлу.

## Область

Уже установлен конфликт слева. Только для двух [проверенных форм
чтения](DUAL_INSTALL.md) справа действие с известным конфликтом
может стать местом сообщения. [Сборщик](owner_sources.sh) загружает
[first_forward.nova](first_forward.nova) и запоминает при первом
кандидате индекс первой привязки вперёд. При отсутствии такой
привязки берётся длина таблицы. Для каждой функции отдельно сравнивает
с границей индекс сразу за её телом. Равенство допустимо.

Привязка в **последующей** функции больше не мешает уточнению.
При вызове вперёд после присваивания в самой f или в **предыдущей**
функции перенос блокируется. Иначе Python может посетить другое
ошибочное тело до проверки присваивания. Правило остаётся достаточным.
Оно способно блокировать перенос в независимом теле. Порядок отклонения
циклов, ошибок сигнатур и неподдержанных форм в B4 и Python может
различаться. Уточнение не меняет ни порядок вычисления, ни допуски.

## Проверки

* В [регрессионном тесте](../test_bootstrap_loan_action01.py)
  с кириллицей и CRLF до переноса две ошибки 6:16 вместо 6:38.
  После переноса все варианты прошли. Проверялись точные интервалы
  байтов и в том числе случаи с ошибочной зависимостью внутри тела.
* При [проверке исходников](front_install.py) все 41 выходной файл
  пяти профилей и 32 отпечатка после разделения фаз совпали с #400.
  В изолированном PATH без Python и Git все 24 повреждения опор и
  8 случаев отсутствия входных файлов остановлены до вызова seed.
  20 контролей дошли до заглушки, в том числе после удаления старого
  owner_order.nova из временной копии. Исторический сборщик #397
  [закреплён](front-install/before.sh) с проверкой SHA-256.
* 64 комплекта ранее неподменённых сборщиков получены из #397 штатной
  сборкой. Совпали [обычная матрица](front-order/plain.json) и
  [матрица с --array-shrink](front-order/shrink.json) кандидата #400.
  Для каждого комплекта проверено 975 ответов check-series. У четырёх
  с --array-shrink без разделения и упаковки дополнительно проверены
  оба порядка, одиночные check и emit. Для чтения невидимых вторых
  ошибок использованы отдельные наблюдатели частной стадии. Совпали
  [ответы #400](front-order/prefix.json) и 36 дополнительных случаев.
  При сравнении с #397 изменились 38 позиций в 37 разных текстах,
  все совпали с Python. Сохранены 78 допусков и отпечатки C.
* Минимальный запас входа генератора 3 159 байт, проверки 27 163.
  При полном совпадении с #400 справедлива [прежняя оценка времени
  команд](FRONT_ORDER.md) на 129 024 соседних парах. В приёмке
  заново время не измеряли.
* [128 повторных установок](front-install/matrix.json) от нового
  owner и counter без --array-shrink, с серией и без неё. Получены
  64 разных манифеста. В 16 случаях отдельно выпущен check-series.
  В [отрицательных сценариях](front-install/negative.txt) проверены
  128 отказов и 4 восстановления. Сверялись последовательность вызовов,
  код выхода, сохранность seed и занятого пути, удаление незавершённых
  файлов и последующая сборка.
* По 200 575 наблюдений в архиве [owner с --array-shrink](loan-action/archive.txt)
  и [counter без него](front-order/counter.txt). Совпали потоки ответов
  и тел. Допусков 5 829 и 5 649 соответственно. В наборе owner
  дополнительно 145 программ проекта, 47 допусков. Для reset_count
  проверены повторные установки с двумя компиляторами, лимиты входа
  и вывода, 166 программ и [23 040 исполнений](diagnostic-results/reset-count-exec.txt),
  включая переполнение и видимые записи перед остановкой.
  [Замена исторического входа 90](dual-install/fixture.txt) вновь
  проверена в группе из 31 155 текстов. Полный медленный поштучный
  повтор reset_count из #397 в этот этап не входит.
* Из [чистого архива](front-install/clean.txt) этой реализации выданы
  20 установок. Две начаты с Python, ещё 18 от уже полученного emit,
  включая возврат к профилю без методов. Отдельно собраны 6 check-series.
  В архиве сохранены только необходимые для выпуска файлы.
* Для четырёх комплектов проверены [инструментированные
  сборки](front-order/san.txt) GCC и Clang, с разделением фаз и без
  него. В каждой проверены три команды, 975 записей серии, 116 отдельных
  проверок и 36 дополнительных случаев, включая крайние размеры. Из
  compiler пройдены примеры compact и choose и 1 223 теста в 257 модулях
  на 4c85b679, запуск модулями в четыре процесса.

## Повторение

Из compiler/bootstrap. Python 3.10+ без -O, Linux x86-64, полный клон,
Bash, GCC 14.2 и Clang 19.1.7 в PATH. Для проверки хешей нужна
совместимая сборка инструментов. Для последних команд нужны ASan и
UBSan, при отдельной установке задать CLANG_SAN_RESOURCE. Быстрые
проверки сохраняемых данных и исходников

```bash
set -euo pipefail
ulimit -c 0
python3 -BS front_install.py
python3 -BS front_install.py --verify front-install/matrix.json
python3 -BS front_audit.py
python3 -BS front_edge.py | cmp front-order/edge.txt -
python3 -BS front_matrix.py | cmp front-order/matrix.txt -
python3 -BS front_cost.py | cmp front-order/price.txt -
```

Старый seed и комплекты для сверки можно взять из #397. Также
воспроизведены их манифесты с исходников до этой правки. Использовать
свежий временный каталог, сохранить переменные до конца повторения.

```bash
tmp=$(mktemp -d)
mkdir -p "$tmp/tree"
git -C ../.. archive b5d93d55 -- 'compiler/*01.py' 'compiler/*01/*.py' 'compiler/*01.h' \
   'compiler/bootstrap/*.py' 'compiler/bootstrap/*.nova' 'compiler/bootstrap/*.sh' \
   'compiler/bootstrap/*.h' 'compiler/bootstrap/*.c' | tar -xf - -C "$tmp/tree"
(cd "$tmp/tree/compiler/bootstrap";bash build_b4.sh --profile owner --cc gcc --with-series --array-shrink "$tmp/seed")
python3 -BS front_stage.py "$tmp/seed/emit" "$tmp/old" stock --jobs 1
(cd "$tmp/tree/compiler/bootstrap";bash build_b4.sh --profile counter --cc gcc --with-series --seed "$tmp/seed/emit" "$tmp/prior")
new="$tmp/kits"
python3 -BS front_matrix.py --installed --stock "$tmp/old" --new "$new" --jobs 3
python3 -BS front_install.py --reissue "$new" --jobs 3 > "$tmp/matrix.json"
python3 -BS front_install.py --verify "$tmp/matrix.json"
python3 -BS front_install.py --negative "$new" > "$tmp/negative.txt"
python3 -BS front_install.py --archive "$new" 4c85b679 | cmp front-install/clean.txt -
python3 -BS front_san.py --installed "$new/B" | cmp front-order/san.txt -
```

Для невидимой части диагноза нужна пара наблюдателей на каждый
сборщик. У текущей установки заимствуется только вспомогательный
наблюдатель с проверенным отпечатком.

```bash
python3 -BS front_stage.py "$tmp/seed/emit" "$tmp/probe" prefix --jobs 1
cp -a "$new/B" "$tmp/current"
cp "$tmp/probe/"*-trace "$tmp/current/"
python3 -BS front_audit.py --kits "$tmp/old" "$tmp/current" --out "$tmp/out"
for v in stock prefix; do cmp "$tmp/out/$v.json" "front-order/$v.json"; done
python3 -BS front_edge.py --kits "$tmp/old" "$tmp/current" --new "$tmp/edge.json" | cmp front-order/edge.txt -
cmp "$tmp/edge.json" front-order/edge.json
python3 -BS front_marker.py "$tmp/old" "$tmp/current" | cmp front-order/marker.txt -
python3 -BS loan_archive.py "$tmp/old/owner-gcc" "$new/B/owner-gcc" | cmp loan-action/archive.txt -
python3 -BS front_counter.py "$tmp/prior" "$new/B-plain/counter-gcc" | cmp front-order/counter.txt -
for cc in gcc clang; do
    bash build_reset_count.sh --cc "$cc" "$new/B-plain/owner-$cc" "$tmp/reset-$cc"
done
python3 -BS reset_count_compare.py "$new/B-plain/owner-gcc" "$tmp/reset-clang"
args=("$new/B-plain/counter-gcc" "$tmp/reset-gcc" "$tmp/reset-clang")
python3 -BS reset_count_exec.py "${args[@]}" | cmp diagnostic-results/reset-count-exec.txt -
python3 -BS dual_fixture.py "$new/B-plain/counter-gcc" | cmp dual-install/fixture.txt -
```

## Решение

Перенос принят для двух профилей. Для возврата к прежним позициям
взять весь проверенный комплект #397 либо заново выпустить его из
дерева b5d93d55 штатным способом. Сохранять манифест комплекта,
не смешивать старые и новые команды. Оценивать пользу дальнейшего
ослабления условия следует по независимым ошибкам и стоимости
исправления. Доля переносов в специально подобранной сетке не даёт
оценки частоты таких конфликтов в проектах.
