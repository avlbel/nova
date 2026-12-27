# Установка и повторная сборка автономного B4

27 декабря 2026 года по UTC. После [#317](https://github.com/avlbel/nova/pull/317) на `9b973bb`. [План](B4_PROFILES_PLAN.md) `2f98a88`, реализация `a9b2ce1`, уточнение отрицательных проверок `96606b9`.

## Что можно запустить

В owner и counter доступен [--with-series](SERIES_INSTALL.md). По этому ключу к установке добавляется check-series для 1–16 библиотек с короткими ответами. Базовый профиль его отклоняет.

Из compiler/bootstrap в Linux x86-64 с Python 3, Bash, GNU coreutils, awk, cmp, GCC или Clang и заголовками C11. Отсутствие --profile равносильно base. Вариант выбирается явно при сборке.

```bash
set -euo pipefail
out=$(mktemp -d)
bash build_b4.sh --profile owner --cc gcc "$out/owner"
"$out/owner/check" < ../versus_c/integration/sensor.nova
bash "$out/owner/c11.sh" --diagnostics=json < ../versus_c/integration/sensor.nova > "$out/lib.c"
gcc -std=c11 -pedantic-errors -fsyntax-only "$out/lib.c"
bash build_b4.sh --profile counter --cc clang "$out/counter"
bash build_b4.sh --seed "$out/counter/emit" --cc clang --profile counter "$out/again"
cmp "$out/again/SHA256SUMS" "$out/counter/SHA256SUMS"
(cd "$out/again" && sha256sum --strict --check SHA256SUMS)
```

| Выбор | Возможности | Установленные файлы |
|---|---|---|
| [base](KIT.md) | Исходный профиль библиотек. Отказ на объявлении локального владельца в sensor | emit, prefix.h, c11.sh, SHA256SUMS |
| [owner](OWNER.md) | Добавлены вызов с отброшенным результатом и один статический участок создания локального Array&lt;usize&gt; на функцию | То же и check |
| [counter](CHECKED_COUNT.md) | Тот же допуск. Условное увеличение локальной usize на единицу в узком случае заменяется на проверяемое сложение с условием | То же и check |

Команда check читает один модуль, возвращает 0 без вывода при допуске к этому профилю или 2 с одной строкой JSON в stderr при отказе. Команда emit --diagnostics=json выдаёт тело C, c11.sh добавляет заголовок. Прежние [границы вместимости](HEADROOM.md), ограничение текста 131 072 байта и [формат диагностики](DIAGNOSTICS.md) остаются. Допуск к профилю не гарантирует, что тело поместится при заданной вместимости. Программа не может сменить профиль. Вне него остаётся доступен полный компилятор nova01.py. Порог к C на длинных массивах у counter пока [не достигнут](../versus_c/integration/COUNTER_BENCH.md).

## Граница доверия

* [Сборщик](build_b4.sh) без --seed для расширений сначала делает обычный комплект во временном каталоге рядом с назначением. С --seed FILE запускается указанный исполняемый файл. Передавайте доверенный emit того же профиля или базовый emit проверенной версии. Начальный генератор, исходники, ручные драйверы и префикс C, компилятор C и системные утилиты входят в доверенную часть. Для повторной установки с --seed не нужны Python, Git и сохранённый каталог сборки. Скрипты и исходники Nova по-прежнему нужны. Сверка SHA256SUMS проверяет целостность при наличии доверенной копии манифеста.
* [Общая цепочка](variant_chain.sh) проверяет совпадение C генератора и проверки с первого поколения для owner. Для counter исходный генератор может не применять преобразование к себе. Здесь сравниваются поколения со второго по четвёртое. В обоих случаях должны совпасть два последних исполняемых генератора. После сборки проверки и записи манифеста каталог публикуется через mv -Tn с контролем переноса. При отказе нет повторной попытки через Python или базовый профиль. Передача counter как начального генератора для owner может дать отличный C первого поколения и отказ. Используйте тот же профиль.
* Остаются доступны build_owner.sh и build_counter.sh со старым аргументом KIT. Эти команды отдельно проверяют соответствие prefix.h из KIT. У --seed FILE такого файла в аргументах нет. Заголовок берётся из текущих исходников.

## Воспроизведение приёмки

[Малая регрессия](../test_bootstrap_profiles01.py) до изменения воспроизвела отказ 2 при выборе owner. После изменения проверяет сохранение базового отказа, различие C двух профилей, их повторную сборку и защиту назначения. Вторая проверка ниже требует оба C-компилятора и diff. Для инструментированных приложений на Clang при необходимости укажите CLANG_SAN_RESOURCE.

```bash
set -euo pipefail
out=$(mktemp -d)
for profile in base owner counter; do
    for cc in gcc clang; do
        bash build_b4.sh --profile "$profile" --cc "$cc" "$out/$profile-$cc"
    done
done
bash profile_install.sh "$out" | cmp - diagnostic-results/profile-install.txt
bash pack_check.sh "$out"/{base-gcc,base-clang,owner-gcc,owner-clang} | cmp - diagnostic-results/pack-owner.txt
python3 -S counter_compare.py "$out"/{owner-gcc,base-gcc,base-clang} | cmp - diagnostic-results/counter-compare.txt
python3 -S counter_replay.py "$out"/{owner-gcc,counter-gcc,counter-clang} | cmp - diagnostic-results/counter-replay.txt
python3 -S counter_exec.py "$out"/{owner-gcc,counter-gcc,counter-clang} | cmp - diagnostic-results/counter-exec.txt
python3 -S owner_exec.py "$out"/{counter-gcc,counter-clang} | cmp - diagnostic-results/owner-exec.txt
(cd .. && python3 -m unittest -v test_bootstrap_profiles01 test_bootstrap_checked_count01 test_bootstrap_owner01 test_bootstrap_discard01)
cd ../versus_c/integration
kits=("$out"/{owner-gcc,owner-clang,counter-gcc,counter-clang})
python3 -S counter_bench.py "${kits[@]}" --match counter_bench
python3 -S counter_bench.py "${kits[@]}" --sanitize
```

Для двух последних команд нужны версии инструментов [измеренной серии](../versus_c/integration/COUNTER_BENCH.md). Побайтовое совпадение с сохранёнными хешами относится к окружению той сборки.

## Результаты приёмки

* Проверена реализация `a9b2ce1` с уточнениями стенда `96606b9`. При совмещении с `da8ee3e` реализации и стенды не изменились. [Стенд установки](profile_install.sh) подтвердил [шесть комплектов](diagnostic-results/profile-install.txt). Все 28 файлов совпали с ранее собранными комплектами из двух цепочек, включая манифесты. Для каждого варианта сверены обычная установка, старая команда, повтор из базового генератора и сборка от своего варианта с другим C-компилятором. При работе с --seed в отдельном дереве только исходники и утилиты из списка стенда. Для каждого полученного каталога после переноса проверены файлы, права исполнения и манифест.
* Неизвестный и повторный профиль, пустое значение и пустой путь, уже существующий каталог и оборванная ссылка отклоняются. Не удалась установка без Python и без начального генератора, при ошибке генератора, пустой выдаче, несовместимом C, подмене префикса прежнего комплекта и при принудительном отказе C-компилятора на последней сборке check. Частичного результата не осталось. В первой версии контроля дописывание в конец prefix.h вызывало сообщение cmp об EOF в stderr. Для однозначной проверки отличия в stdout заменён первый байт.
* Повторены [проверки counter](CHECKED_COUNT.md) и [локального массива](OWNER.md) по командам выше. Прежние журналы совпали полностью. В 200 575 обращениях 5649 допусков. Подтверждены только ожидаемые 1835 замен в 703 выдачах C. Повторены 9216 запусков с наблюдением памяти для счётчика и 15 552 для массива. Через новые комплекты воспроизведены 48 приложений и контрольные отпечатки входов и результатов, отдельно прошли 40 инструментированных приложений. Время их исполнения заново не измерялось.
* Пять профильных тестов и пример установки в начале документа прошли. Следующий вопрос — стоимость работы самих установленных компиляторов на одинаковых входах.
