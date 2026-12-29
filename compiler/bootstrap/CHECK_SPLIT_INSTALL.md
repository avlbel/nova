# B4. Отдельная установка двухфазной проверки

Исторический опыт. Для воспроизведения исходных сборок и сверки
их отпечатков взять 3a5a07b2. [Текущая установка и команды
повторения старых серий](LOAN_INSTALL.md).

29 декабря 2026 года по UTC. После #375 (cb33f271).
[Условия](CHECK_SPLIT_INSTALL_PLAN.md) 11092c79, установщик b1c3e336,
приёмка 6672a380. Linux x86-64, GCC 14.2 и Clang 19.1.7.

## Запуск

В [профилях owner и counter](B4_PROFILES.md) ключ --split-check
установщика выбирает две фазы в одиночной и пакетной проверках.
После привязки имён известны размеры двух таблиц, при раннем отказе
память под граф вызовов не запрашивается. В [предыдущем опыте](CHECK_SPLIT.md)
на плотной ошибке пик запросов был ниже на 32,79%, медиана RSS снизилась
на 128 КиБ. На других крупных входах RSS мог вырасти на 128 КиБ.
Ускорение не установлено. Для сохранения прежнего варианта достаточно
пропустить ключ.

Из compiler/bootstrap. Без доверенного emit для первой сборки нужен
Python. Для сравнения архивных байтов требуется та же цепочка сборки.

```bash
set -euo pipefail
out=$(mktemp -d)
bash build_b4.sh --profile owner --split-check --with-series "$out/b4"
(cd "$out/b4" && sha256sum --strict -c SHA256SUMS)
"$out/b4/check" < ../versus_c/integration/sensor.nova
"$out/b4/check-series" ../versus_c/integration/sensor.nova ../versus_c/stream/work.nova
bash build_series_check.sh --split-check --local --brief --cc gcc "$out/b4" "$out/fresh"
cmp "$out/fresh" "$out/b4/check-series"
bash build_b4.sh --profile owner --seed "$out/b4/emit" --with-series "$out/old"
cmp "$out/b4/emit" "$out/old/emit"
```

Ожидаются два нуля в отдельных строках от пакетной команды. Проверять
нужно и код процесса, и все строки. [Контракт ответов](SERIES_INSTALL.md)
сохранён. Отдельный сборщик принимает --split-check перед --local и
--brief. Режим и компилятор C должны соответствовать установленной
команде check, иначе сверка байтов не разрешит выдать пакетную команду.
Для обычного проверяющего --split-check указывать не нужно.

| Ключи фаз | emit | check, check-series |
|---|---|---|
| Без ключей | Исходный | Исходные |
| --split-steps | Две фазы | Исходные |
| --split-check | Исходный | Две фазы |
| Оба ключа | Две фазы | Две фазы |

--with-series добавляет check-series. --pack-columns работает только
с текстом генератора. Выбор из предыдущего комплекта не наследуется
через --seed. Для возврата к первоначальным вариантам можно от того
же emit установить новый комплект, пропустив оба ключа фаз.

## Что изменилось

[Извлечение функций Nova](split_sources.sh) отделено от преобразования
драйвера emit. При двух ключах [сборщик](variant_chain.sh) передаёт
обоим приложениям один фрагмент. При одном --split-check получение
фрагмента не меняет ни исходник генератора, ни его драйвер. Порядок
проверок и договор о первом отказе остаются в Nova. [Драйвер](check_split_sources.sh)
получает вызовы и время жизни рабочих массивов из split_body.c.
Выпуск проверяющего в поколении один, и из него компилируются обе
команды. Сохраняются проверки совпадения C в поколениях 1–3 у owner,
2–4 у counter и двух последних emit. Не меняются ограничения на вход,
JSON, программа пользователя, nova01.py и режимы по умолчанию.

## Проверка установки

* [Матрица](check_install.py), [64 установки](check-install-results/matrix.json).
  На четыре пары профиль/компилятор все сочетания четырёх ключей.
  При выключенных опциях исключали соответствующие файлы из сборки.
  Сверены входы компилятора C, последнее тело проверяющего, SHA-256,
  состав комплекта, права исполнения и байты с отдельной сборкой.
  Для каждого установленного файла использованы две серии измерений
  [проверяющих](CHECK_SPLIT.md) и [генераторов](SPLIT.md).
  Замена файла вместе с пересчитанным манифестом выявлена сравнением
  с внешним эталоном. Отдельная сборка пакета отвергла все восемь
  несовпадений режима. В конце [протокола](check-install-results/run.txt)
  шесть отпечатков архива. Повторены 200575 решений и 5649 допусков
  на каждую из восьми пакетных команд.
* [Восстановление](check_install_archive.py) из архива b1c3e336.
  [Протокол 19 установок](check-install-results/archive.txt).
  В первых 17 задан доверенный seed. В PATH не было Python и Git.
  Это проверка зависимостей. Доверенными считаются также инструменты C.
  Сборка без seed и Python отказала, с Python отдельно прошли owner
  GCC и counter Clang. Сверены пути с пробелами и обратной косой чертой.
  Для counter от base Clang через GCC, Clang и снова GCC совпали
  содержимое и права всех файлов первого и последнего комплектов GCC.
  При повторе от собственного emit проверены режим без серии и возврат
  к обычному проверяющему. На каждом комплекте вызваны check и c11.sh
  на восьми входах. В 15 комплектах с серией проверены длины 1…16,
  0 и 17, ошибка чтения среди успехов и отказ записи. Восемь отдельных
  сборок пакетной команды совпали с установленными.
* [Отказы](check_install_fail.py) на counter GCC.
  [Протокол](check-install-results/refusals.txt) содержит результаты
  58 отказов и одного успешного восстановления. Включены 9 случаев
  интерфейса и назначения, 20 пропусков и повторов меток, 2 повреждения
  фрагмента, 14 остановок или пустых ответов seed, 3 рассогласования C
  при упаковке, 5 случаев превышения размера, 3 расхождения поколений
  и 2 поздних отказа компилятора C. Сохранены первый сбой и старое
  назначение, новый комплект при ошибке не появился. Временный
  generator.nova длиной 131073 восстановился с --pack-columns.
  Для check.nova такого исключения нет.

## Проверка прежних вариантов

Первое сравнение вывода profile_install.sh с
[архивом профилей](diagnostic-results/profile-install.txt) остановилось
в первой строке. Ранее сохранённые шесть хешей относятся к старой
реализации, до исправлений диагностики. В series_install.py также
используются старые хеши. Исходные протоколы не менялись.

[Отдельная проверка](check_install_prior.py) собрала все шесть вариантов
из родительской ревизии #375 от её исходников на Python. Каждый файл
обычных установок без пакетной команды и право исполнения совпали.
[Текущая установка](check-install-results/profile.txt) и
[сборка из родительской ревизии](check-install-results/prior.txt)
дают одинаковые шесть хешей. В копии входов для series_install.py
вместо старых отпечатков переданы проверенные данные #375. Повторены
четыре пути получения каждого из четырёх пакетов, включая затруднения
с назначением и поздний отказ. Выводы split_install.sh и column_install.py
совпали с прежними [логом фаз](diagnostic-results/split-install.txt)
и [логом упаковки](diagnostic-results/column-install.txt).

## Повторение приёмки

В полном клоне из compiler/bootstrap. Нужны компиляторы и утилиты как
в [приёмке профилей](B4_PROFILES.md). Для работы с архивом использованы
Python 3.12.14, Git 2.56.1, GNU ld 2.44, Bash 5.2.37, mawk 1.3.4 и
coreutils 9.7. При других версиях инструментов возможны другие хеши.
Воспроизведение измерений требует их исходного окружения. Порог времени
в этой проверке не измеряется повторно, сверяются байты исполняемых файлов.

```bash
set -euo pipefail
export LC_ALL=C
d=$(mktemp -d)
kits="$d/kits"
mkdir "$kits" "$d/plain"
for cc in gcc clang; do
    for p in base owner counter; do
        t=$p-$cc
        bash build_b4.sh --cc "$cc" --profile "$p" "$d/plain/$t"
        if [[ $p == base ]]; then
            cp -R "$d/plain/$t" "$kits/$t"
        else
            bash build_b4.sh --cc "$cc" --profile "$p" --with-series "$kits/$t"
        fi
    done
done
python3 -BS check_split.py "$kits" "$d/ref" > "$d/build.json"
python3 -BS check_install.py "$kits" "$d/ref" --jobs 3 --new "$d/matrix.json"
cmp "$d/matrix.json" check-install-results/matrix.json
python3 -BS check_install_archive.py "$kits" --revision b1c3e336 | cmp - check-install-results/archive.txt
python3 -BS check_install_fail.py "$kits" | cmp - check-install-results/refusals.txt
bash profile_install.sh "$d/plain" | cmp - check-install-results/profile.txt
python3 -BS check_install_prior.py "$d/plain" "$kits" | cmp - check-install-results/prior.txt
bash split_install.sh "$kits" | cmp - diagnostic-results/split-install.txt
python3 -BS column_install.py "$kits" | cmp - diagnostic-results/column-install.txt
```
