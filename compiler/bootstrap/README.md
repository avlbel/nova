# Самохостинг Nova

[Второй локальный массив в одной области](PAIR_INSTALL.md) доступен
после пересборки owner и counter. Из этой папки проверить
`python3 -BS candidate_inputs.py` и
`python3 -BS candidate_accept.py --verify pair-install/reissue.json`.

[Граница проверки зависимостей](FRONT_INSTALL.md) сохранена.
Проверить её архив через
`python3 -BS front_install.py --verify front-install/matrix.json`.
Для исторической приёмки живых исходников использовать 23592e2a.

[Уточнение места конфликта во вложенных методах](RECEIVER_PATH.md)
проверено только в отдельной копии. В установку не перенесено.
Для сверки из этой папки — `python3 -BS receiver_path_replay.py`,
`python3 -BS receiver_path_cost.py` и `python3 -BS receiver_path_order.py`.

[Общий выбор места конфликта B4](LOAN_INSTALL.md) доступен
после пересборки без новых ключей. Из этой папки проверить
`python3 -BS loan_install.py` и [цену команд](LOAN_COST.md) через
`python3 -BS loan_cost.py --parent loan-cost --details`.
Быстрая проверка из compiler — `python3 -m unittest -v test_bootstrap_loan_action01 test_bootstrap_loan_oracle01`.

Состояние на 27 декабря 2026 года по UTC. Задача — постепенно собрать достаточный компилятор на самой Nova и сохранить проверяемую цепочку от исходного Python. Текущие приоритеты в [дорожной карте](../../ROADMAP.md#самохостинг-bootstrap), последняя проверенная ревизия в [журнале](../../RESEARCH_STATE.md).

## Что уже можно запускать

[Компактные сводки](COMPACT_REPLY.md) для агента — `python3 -S series.py inspect-json ../examples/v01/choose.nova ../generalization/tree.nova`. Для одного файла доступен `python3 -S ../nova01.py --library --inspect --compact-json ../examples/v01/choose.nova`.

Для списка из 1–16 библиотек — `python3 -S series.py check ../examples/v01/choose.nova ../generalization/tree.nova` или тот же список с inspect. Проверить status в каждой строке. [Установка --guards](INSTALL.md) переносит разрешение имён из if let и while let в парсер на Nova.

Для операторов remove и truncate изменяемого `Array<usize>` доступна
[установка --array-shrink](ARRAY_INSTALL.md). Из этой папки выполните
`bash build_b4.sh --profile owner --array-shrink DEST`.
Для counter замените имя профиля. При отдельной сборке серии укажите
--array-shrink первым, в том числе перед --split-check.

В owner и counter [--split-check](CHECK_SPLIT_INSTALL.md) при установке
откладывает запрос графа в check и check-series. Ключ --split-steps
отдельно управляет emit. Для пакетной команды в комплекте нужен
--with-series. В build_series_check.sh укажите --split-check перед
--local и --brief, если установили такой проверяющий.

Для [автономной проверки B4](SERIES_CHECK.md) через расширенную установку — `bash build_series_check.sh --cc gcc KIT DEST`. Команда DEST принимает 1–16 путей, каждый модуль проверяется независимо. Вывод содержит по одной строке JSON с полями status и error. Нужны код процесса 0 и status 0 на каждом входе. Успех процесса допускает отказы отдельных модулей.

Для [установки пакетной проверки вместе с компилятором](SERIES_INSTALL.md) — `bash build_b4.sh --profile owner --with-series DEST`. Также доступно для counter. В DEST/check-series формат короткий. Общий успех требует код 0 и ровно по одной строке 0 на каждый путь.

[Цена списка](SERIES_COST.md) на 16 коротких корректных модулях 0,73–0,76 мс против 9,31–9,50 мс по одному. Для одного короткого модуля выгоднее прежний check. На крупных текстах в одном процессе возможен рост RSS.

Сборка [--local](SERIES_LOCAL.md) возвращает крупные рабочие массивы Linux после каждого модуля. Новый способ выбирается явно при сборке пакета.

Для [короткого ответа](SERIES_REPLY.md) при сборке добавить --brief перед --cc. На каждый модуль команда пишет 0 при допуске, 1 при ошибке чтения, объект JSON при отказе. Проверять все строки и код выхода.

Для выпуска библиотеки без Python после первой сборки используйте [комплект B4](KIT.md) с отдельной [диагностикой](DIAGNOSTICS.md). Из compiler/bootstrap выполните `bash build_b4.sh "$out/b4"` при существующем рабочем каталоге out, затем `bash "$out/b4/c11.sh" --diagnostics=json < module.nova > lib.c`. Поддержано подмножество для повторной сборки генератора. Ниже перечислены варианты установки с Python.

Для [установки расширенного комплекта](B4_PROFILES.md) укажите --profile owner либо --profile counter. Оба доступны одной командой, например `bash build_b4.sh --profile owner "$out/owner"`. После установки используйте `"$out/owner/check"` и `bash "$out/owner/c11.sh" --diagnostics=json` со входом через stdin. При повторной сборке с --seed достаточно доверенного emit этого же профиля, компилятора C, исходников и системных утилит. Отдельные скрипты ниже сохранены для повторения опытов.

[Время check и emit у двух установок](PROFILE_COST.md). На шести крупных модулях разница генерации у owner и counter меньше процента, check с GCC у counter занимает на 1,6–3,3% больше времени.

Для [проверки модуля до генерации C](NATIVE_CHECK.md) соберите из комплекта отдельную команду `bash build_check.sh "$out/b4" "$out/b4-check"`. Проверьте `"$out/b4-check" < module.nova`. Успех профиля B4 даёт статус 0 без вывода, отказ даёт 2 и одну диагностику JSON в stderr. Для полной проверки языка остаётся nova01.py.

[Цена проверки модуля](NATIVE_COST.md) по двум сериям. На трёх крупных текстах медианы отношений времени check к emit меньше 0,66. В первой серии нарушен порог контроля повторов. Для пересчёта выполнить `python3 -S native_time.py native-cost`.

В [варианте с неиспользуемым результатом](DISCARD.md) соберите `bash build_discard.sh "$out/b4" "$out/variant"`. Для него доступны `"$out/variant/check"` и `bash "$out/variant/c11.sh" --diagnostics=json` со входом через stdin. Вызов в позиции оператора сохраняет вычисление всех аргументов и самой функции.

Для [позиции оператора при отказе B4](LOCATIONS.md) из доверенного комплекта выполните `bash build_locate.sh "$out/b4" "$out/locate"`. Пример `"$out/locate" < ../examples/v01/compact.nova` даёт статус 2 и указывает на позицию 19:5. Две причины JSON отличаются от исходной команды.

[Контракт локального `Array<usize>`](LOCAL_OWNER.md) содержит исполняемую проверку эталона через штатную Nova 0.1. В [комплекте owner](OWNER.md) этот контракт проходит. Соберите `bash build_owner.sh "$out/b4" "$out/owner"`. Из compiler/bootstrap выполните `"$out/owner/check" < ../versus_c/integration/sensor.nova` или `bash "$out/owner/c11.sh" --diagnostics=json < ../versus_c/integration/sensor.nova`. Базовый B4 сохраняет отказ на создании владельца.

[Сравнение исполнения](../versus_c/integration/OWNER_BENCH.md) на двух программах с одним локальным массивом. Комплект пока отстаёт от ручного C, особенно на условном подсчёте в sensor.

В [варианте counter](CHECKED_COUNT.md) после подготовки исходного комплекта выполните `bash build_counter.sh "$out/b4" "$out/counter"`. При простом условном инкременте локальной usize на месте if выдаётся проверяемое сложение с уже вычисленным условием. Компилятор проверяет и собственные исходники.

[Сравнение с owner](../versus_c/integration/COUNTER_BENCH.md) показывает выигрыш на длинной калибровке в исходном порядке и замедление на короткой. В штатной Nova отдельные доказательства и слияние в этих задачах дают лучший результат на миллионе элементов.

Для короткого вопроса об источниках возвращаемой ссылки есть отдельная [команда refs](REFS.md). Из готового комплекта собирается без Python. Вне профиля обязательно обратиться к полному компилятору.

Проверка [цены запроса](REFS_COST.md) по сохранённой серии без повторной сборки — `python3 -S refs_time.py --match refs-results`.

Для первого конфликта заимствования при передаче массива в прямом коде предусмотрена [сборка с --loans](LOANS.md). Быстрая проверка — `python3 -S loan_check.py --smoke`. [Примеры с ветвями](LOAN_BRANCH.md) пока получают отказ от прогноза.

У [прохода по продолжениям](PATHS.md) на Nova для ветвей проверяется фактическая достижимость чтения и отдельно позиция, выбранная для пояснения. Быстрая проверка — `python3 -S path_check.py --smoke`.

В [сборке с --paths](REFS_PATHS.md) для агента теперь доступны и ответы на развилках. Быстрая проверка — `python3 -S refs_paths.py --smoke`.

В [обновлённой сборке с --paths](REFS_SPAN.md) устранён прежний отказ на 168 передачах в цепочке. Проверка сохранённой серии — `python3 -S refs_span_time.py --match refs-span-results`.

[Функции без результата в той же сборке](REFS_UNIT.md). Проверка задержки по сохранённой серии — `python3 -S refs_span_time.py --unit --match refs-unit-results`.

[Две функции и один вызов](CALL_ROOTS.md) — исходный отказ на 48 модулях до подключения подстановки.

[Происхождение ссылки через вызов на Nova](SUBSTITUTE.md) — отдельная проверка на таблицах. Запуск `python3 -S substitute_check.py --smoke`. [Цена явного имени функции](SUBSTITUTE_CONTROLS.md#цена-имени) рассчитана без изменения команды.

[Именованный ответ в --paths](REFS_CALLS.md) для двух функций. Проверка сохранённой серии c повторами и ценой фильтрации — `python3 -S refs_calls_time.py --match refs-calls-results`.

[Проверка всех файлов проекта](REFS_CORPUS.md) не нашла подходящих пар. [Одна функция и структуры](RECORD_ROOTS.md) — проход на Nova. [Перенесён в --paths](REFS_RECORDS.md). Получен один новый ответ на неизменённых файлах. Проверка серии — `python3 -S refs_calls_time.py --records --match refs-records-results`.

В [опыте с двумя порядками обхода](RANK.md) проверяется совместная достижимость операторов. Быстрый тест — `python3 -S rank_check.py --smoke`.

[Списки обращений](INDEX_PATHS.md) проверяются по каждому владельцу и его ссылкам. Быстро — `python3 -S index_check.py --smoke`.

[Запросы на отрезках](SPAN.md) для общего продолжения — `python3 -S span_check.py --smoke`.

[Передача массивов без возвращаемого значения](UNIT_MOVES.md) — `python3 -S unit_check.py --smoke`.

Каждая установка ниже создаётся в **новом** каталоге и выводит путь к своей команде nova01.py. Ключи установки не передаются команде компиляции программы. У обычной команды нет зависимости от опытных расширений.

| Команда из compiler/bootstrap | Что выполняется на Nova в этой установке |
|---|---|
| `python3 -S ../nova01.py` с аргументами программы | Эталон на Python |
| `python3 -S host.py "$out/lexer"` | [Лексер B1](HOST.md) |
| `python3 -S tree_host.py "$out/tree"` | Лексер, индекс имён и [разбор файла B3](TREE.md), включая [экономную выдачу ошибок](SPARSE.md) |
| `python3 -S tree_host.py "$out/bound" --bindings` | Всё перечисленное для B3 и [разрешение имён](BOUND.md) |
| `python3 -S tree_host.py "$out/plan" --schedule` | Всё перечисленное для B4 и [порядок семантической проверки функций](SCHEDULE.md) |
| `python3 -S emit_host.py "$out/mixed"` | Те же проходы --schedule, [C11 девяти функций произведён самой Nova](EMIT.md). В каталоге также есть самостоятельный генератор emit |
| `python3 -S emit_host.py "$out/records" --records` | [Записи по значению](EMIT_RECORD.md), 12 функций при повторном выпуске генератора и 11 в расширении парсера |
| `python3 -S emit_host.py "$out/calls" --calls` | [Вызовы и отбор по зависимостям](CYCLE.md), 14 функций при повторном выпуске генератора и 13 в расширении |
| `python3 -S emit_host.py "$out/views" --views` | [Строки](VIEW_CYCLE.md), 24 и 23 функции с результатами по значению |
| `python3 -S emit_host.py "$out/readers" --readers` | [Читатели массивов](READER_CYCLE.md), 33 и 26 функций, проверка ABI дескрипторов |
| `python3 -S emit_host.py "$out/forward" --forward` | [Передача общих ссылок в смешанной сборке](FORWARD_CYCLE.md), 35 из 87 и 27 из 47 |
| `python3 -S emit_host.py "$out/stores" --stores` | [Смешанная сборка с записью в массив](STORE_CYCLE.md), 37 из 87 и 29 из 47 |
| `python3 -S emit_host.py "$out/push" --push` | [Смешанная сборка с процедурами и push](PUSH_CYCLE.md), 78 из 90 и 42 из 47 |
| `python3 -S emit_host.py "$out/places" --places` | [Повторный выпуск всех тел функций](WHOLE.md), [после правки](NESTED.md) 91 из 91 и 47 из 47, [последовательное чтение узлов](PACKED.md) |
| `python3 -S emit_host.py "$out/guards" --guards` | [Условные привязки](INSTALL.md) вместе с последовательным чтением, номерами объявлений и порядком функций |
| `python3 -S emit_host.py "$out/snapshots" --snapshots` | [Тип снимка Store](SNAPSHOT_INSTALL.md) по связи с объявлением, включая все возможности --guards |
| `python3 -S emit_host.py "$out/members" --members` | [Прямые поля снимка](MEMBER_INSTALL.md) по связи с объявлением поля, включая все возможности --snapshots |
| `python3 -S emit_host.py "$out/extended" --extended-fields` | [Расширенные связи полей](RECORD_INSTALL.md) для параметров, индексов, локальных копий, результатов вызова и литералов структур, включая возможности --members |
| `python3 -S emit_host.py "$out/copies" --direct-copies` | [Одна прямая копия](DIRECT_INSTALL.md) из результата вызова либо литерала структуры, включая возможности --extended-fields |

В установках B4 до --places включительно условное связывание `if let` и `while let` после разбора приводит к E_B4. В установках --guards, --snapshots, --members, --extended-fields и --direct-copies для if и while поддержаны такие привязки на верхнем уровне конъюнкции. Восстановление --inspect --partial обходит на Python только независимые от неизвестного вызова функции. В основной команде этих установок ввод файла, проверка типов, заимствований, эффектов, построение IR и генерация по-прежнему используют Python. Для сборки расширения нужен C-компилятор. Бэкенд пользовательской программы выбирается отдельно.

## Короткая проверка

Linux x86-64 с CPython 3.12, заголовками Python, GCC и Clang, как в [окружении B1](B1.md) и [B3](TREE.md). Нужна история Git для восстановления корпуса. Выполнять из compiler/bootstrap. Команды сверяют байты C, решение о типе возврата и отчёты об эффектах. Новые измерения не записываются.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S tree_host.py "$out/plan" --schedule
src=../examples/v01/choose.nova
python3 -S ../nova01.py --library --inspect "$src" > "$out/ref.json"
python3 -S "$out/plan/nova01.py" --library --inspect "$src" > "$out/new.json"
cmp "$out/ref.json" "$out/new.json"
cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova program.nova bind.nova order.nova signature.nova projection.nova locals.nova scalar.nova > "$out/library.nova"
python3 -S subset.py "$out/library.nova"
python3 -S ../nova01.py --library --emit-c "$out/library.nova" -o "$out/ref.c"
python3 -S "$out/plan/nova01.py" --library --emit-c "$out/library.nova" -o "$out/new.c"
cmp "$out/ref.c" "$out/new.c"
python3 -S projection_check.py --smoke
python3 -S projection_scope.py
python3 -S scalar_check.py --smoke
```

Совпадение C в этой проверке показывает, что опытная установка может обработать текущий исходник библиотеки. В [проверке повторной сборки](tree_cycle.py) `python3 -S tree_cycle.py --schedule` сравниваются три поколения C и расширения **для компонента до order включительно**. Отдельная проверка B5 ограничена генератором --places. Полный контроль владения и времени жизни на Nova ещё предстоит реализовать.

## Где продолжить

1. [B0](B0.md) проверяет профиль после обычной компиляции. [B1](B1.md) задаёт токены и позиции. [B2](NAMES.md) присваивает коды написаниям имён. Одинаковое написание в разных областях ещё не означает одно объявление.
2. [Заголовки](HEADERS.md), [литералы](LITERALS.md), [выражения](EXPR.md) и [операторы](PROGRAM.md) дают индексные таблицы целого файла. Их принимает [первый семантический проход](BIND.md). Затем [порядок вызовов](ORDER.md) отделяет построение зависимостей от момента первой ошибки.
3. [Типы заголовков](SIGNATURE.md), [простой возврат](PROJECTION.md) и [локальные значения в ветках](LOCAL.md) проверяются отдельно. В смешанной установке они входят в малый генератор emit. Пользовательские модули в nova01.py всё ещё проверяются на Python. [Скалярные операции](SCALAR.md) позволили проверить девять функций целиком. [Первый генератор C11](EMIT.md) переносит их в смешанную сборку. [Конструкторы записей](RECORD.md) проверены отдельно, включая ещё три функции самой библиотеки. [Проверка ABI записей](EMIT_RECORD.md) расширила смешанную сборку по отдельному ключу.
4. Перед подключением следующего прохода проверять его по отдельному эталону. Для сборки повторять аудит всей команды, стоимость, пик памяти, приоритет ошибок и отрицательные случаи частичных отчётов. Команды --match в отчётах проверяют сохранённые данные. Для новых серий нужен отдельный путь.

[Общая серия измерений](MIXED_COST.md) сопоставляет четыре варианта с Python. [Вторая серия](WHOLE_COST.md) проверяет --push и --places на новых исходниках. Для проверки измерений выполнить `python3 -S whole_summary.py whole-results`. [Восстановление узлов](TRANSFER.md) проверено отдельно через `python3 -S transfer_time.py --match transfer-results`. [Пять ступеней](ARRAY_COST.md) и [сравнение одинаковых текстов](PERSISTENCE.md) разделяют повторный разбор и цену команды. [Совмещённое восстановление](PACKED.md) включено в установку --places. Новая сверка — `python3 -S whole_summary.py --installed installed-results`. Для повторения прежних вариантов со старым декодером нужна история Git с `29e7b8c`.

[Проверка представления Node и старта](NODE_COST.md) — `python3 -S node_report.py node-results`. Слоты не перенесены.

[Независимые запросы за один запуск](SERIES.md) — `python3 -S series_time.py --match series-results`. [Инструмент series.py](INSTALL.md) использует явную сборку циклов. [Стоимость передачи](SERIES_TOKENS.md) зависит от формы JSON.

[Тип условного снимка Store](SNAPSHOT.md) — `python3 -S snapshot_check.py --smoke`. Отдельная проверка таблицы и потребителя, обычный --guards пока выдаёт только связи имён.

[Таблицы, порядок вызовов и CLI с типами снимков](SNAPSHOT_HOST.md) — `python3 -S snapshot_cli.py --smoke`. Измерения читать через `python3 -S snapshot_time.py --match snapshot-results`.

[Длинные условия](WIDE.md) в штатной команде — `python3 -S wide_time.py --match wide-results`. Для побайтной сверки исторических установок брать ревизию `09e64ca`.

[Резервный путь при --ir-split](SCHEDULE_SPLIT.md) восстановлен для установок с расписанием. При использовании этого сочетания пересобрать установки, выпущенные до `a06ab83`.

[Глубокие графы модулей](MODULE_DEPTH.md) проверяются обычным компилятором и --partial без рекурсии обхода. Установки --schedule используют общие обработчики сигнатуры и завершения функции.

[Прямые поля условных снимков Store](SNAPSHOT_FIELDS.md) разрешаются на отдельном стенде B4. Для проверки `python3 -S snapshot_fields.py --smoke`. Сборка --snapshots остаётся контрольной.

[Потребитель прямых полей](MEMBER.md) в отдельной установке проверяется через `python3 -S member_cli.py --smoke`. Для пересчёта времени и памяти `python3 -S member_time.py --match member-results`.

[Поля через локальную копию](COPY_FIELDS.md) проверяются отдельно через `python3 -S copy_fields.py --smoke`. Для [охвата](MEMBER_COVERAGE.md) запустить `python3 -S member_coverage.py --origins`. [Подготовленные цели параметров](PARAM_PREVIEW.md) проверяет `python3 -S param_preview.py`. Эти опыты не меняют установку --members. Дополнительно проверено [чтение собственного модуля](MEMBER_SELF.md).

[Прямые поля параметров структур](PARAM_FIELDS.md) в отдельном проходе проверяются через `python3 -S param_fields.py --smoke`. Для сравнения графов вызовов запустить `python3 -S param_fields.py --order`.

[Установка с полями параметра](PARAM_HOST.md) собирается отдельно через `python3 -S param_host.py "$out/compiler"`, где `out=$(mktemp -d)`. Для проверки запустить `python3 -S param_cli.py --smoke`. [Полная серия](PARAM_COST.md) пересчитывается через `python3 -S param_time.py --match param-results`, [контроль раннего отказа](PARAM_OUTSIDE.md) через `python3 -S param_outside.py --match param-outside-results`. В общий сборщик новый профиль не включён.

[Поля элементов массива-параметра](INDEX_FIELDS.md) доступны через `python3 -S indexed_host.py "$out/compiler"`, где `out=$(mktemp -d)`. Для проверки `python3 -S indexed_fields.py --smoke` и `python3 -S indexed_cli.py --smoke`. [Цена полной команды](INDEX_COST.md) пересчитывается через `python3 -S indexed_time.py --match indexed-results`. [Диагностика](INDEX_CPU.md) через `python3 -S indexed_cpu.py --match indexed-cpu-results`. Установка остаётся отдельной.

[Поля через локальное имя элемента](LET_FIELDS.md) пока проверяются вне установки. Выполнить `python3 -S let_fields.py --smoke` и `python3 -S let_sites.py`. Для сравнения порядка вызовов запустить `python3 -S let_fields.py --order`.

[Поля локальных копий](LET_HOST.md) подключены в let_host.py, 226 из 344 мест модуля --members. [Полная цена](LET_COST.md) с A/A не прошла приёмку. [Импорт и повторы](LET_WARM.md) измерены отдельно.

[Поля локальных результатов вызовов](RESULT_FIELDS.md) подключены в result_host.py. В модуле --members разрешены все 344 места. Для проверки запустить `python3 -S result_fields.py --smoke` и `python3 -S result_cli.py --smoke`. [Полная цена команды](RESULT_COST.md) не прошла приёмку. [Диагностика по CPU](RESULT_CPU.md) на шести текстах не меняет решение. [Четыре пути выпуска](RESULT_KIT.md) воспроизвели parser.c.

[Время запуска и повторных вызовов](PROCESS.md) измерено для --members и result_host.py. Для проверки запустить `python3 -S process_audit.py process-results | cmp - process-results/report.txt`. Прогретый вызов не прошёл контроль разброса.

[Поля через копию параметра структуры](VALUE_FIELDS.md) подключены в value_host.py поверх result_host.py. Проверки — `python3 -S value_fields.py --smoke`, `python3 -S value_cli.py --smoke`. Для пересборки четырьмя путями доступна команда `bash profile_kit.sh value` или `bash profile_kit.sh result` для предыдущего профиля.

[Поля локальных массивов](ARRAY_FIELDS.md) подключены в array_host.py. Проверки — `python3 -S array_fields.py --smoke`, `python3 -S array_cli.py --smoke`, `bash profile_kit.sh array`.

[Поля через методы Pool и Store](METHOD_FIELDS.md) подключены в method_host.py. Проверки — `python3 -S method_fields.py --smoke`, `python3 -S method_cli.py --smoke`, `bash profile_kit.sh method`.

[Пересборка генератора B5](PROFILE_SEED.md) через method_host.py — `python3 -S profile_seed.py --smoke` для начального шага GCC, `python3 -S profile_seed.py` для шести цепочек.

[Поля литералов и копий элементов](RECORD_FIELDS.md) в record_host.py. Установка в новый каталог через `python3 -S record_host.py "$out/compiler"` после `out=$(mktemp -d)`. Проверки — `python3 -S record_fields.py --smoke`, `python3 -S record_cli.py --smoke`, `python3 -S profile_seed.py --records --smoke`. Для пересчёта пробы и запуска полной серии см. [проверку стоимости](RECORD_COST.md). [Границы на шести других модулях](RECORD_MODULES.md).

[Полная приёмка record_host.py](RECORD_FULL.md) прошла на 90 160 точках. Для пересчёта использовать `python3 -S indexed_time.py --profiles --match record-cost` и `python3 -S indexed_audit.py --profiles record-cost`.

[Поля одной копии из вызова или литерала](DIRECT_COPIES.md) в direct_host.py. Установка в новый каталог через `python3 -S direct_host.py out/compiler`. Проверить цели полей через `python3 -S direct_fields.py --smoke`, перехват запасного поиска через `python3 -S direct_strict.py --smoke`.

[Последовательные правки](LET_SEQUENCE.md) проверены в одном загруженном процессе с возвратом к прежнему тексту. Воспроизведение короткой серии — `python3 -S let_sequence.py`. Команда служит для проверки корректности и памяти, не измеряет время.

[Правки одного файла](EDITS.md) через edits.py в [#296](https://github.com/avlbel/nova/pull/296) остаются экспериментом. [Ответы совпали](EDITS_METHOD.md), [приёмка не пройдена](EDITS_COST.md) из-за разброса контрольных запусков. Отдельно проверены [чувствительность данных #295 к длине серии измерений](PIPE_BLOCKS.md), [объём JSON в токенах](EDITS_TOKENS.md) и [отображение C у клиента](EDITS_VIEW.md).

[Полная серия правок](PIPE_COST.md) измерена для временного инструмента с одним запросом за раз. Все сочетания на 8, 16, 32 запросах прошли условия. [Клиент и протокол](PIPE_METHOD.md) предназначены для измерения.

[Условные привязки в if и while](GUARD_BIND.md) проверяются отдельно через `python3 -S guard_check.py --smoke`. Проверка отдельной установки — `python3 -S guard_cli.py`. Установка --places по-прежнему отвергает эти условия.

Для [проверки границ декодера](STREAM_CYCLE.md#границы-декодера) выполнить `python3 -S stream_review.py`. [Контроль одинаковых установок](EARLY.md) повторяется без сборки через `python3 -S early_time.py --match early-results`.

[Проверка условий и повреждённого текста](CONDITIONS.md) описана для первых двух вариантов emit. Для короткой проверки из compiler/bootstrap выполнить `python3 -S emit_check.py --smoke`. Для проверки границы принятия через Clang выполнить `python3 -S emit_mutate.py`.

[Арифметика для одного return](ARITHMETIC.md) собирается через arithmetic_host.py отдельно от установок emit_host.py. Для быстрой проверки выполнить `python3 -S arithmetic_nested.py --count 6 --rows 4`.

[Инициализация и ветви](BLOCKS.md) доступны через arithmetic_host.py --blocks. Для проверки выполнить `python3 -S block_check.py --smoke`.

[Запись в var](UPDATES.md) включается через arithmetic_host.py --updates. Для проверки выполнить `python3 -S update_check.py --smoke`.

[Циклы](LOOPS.md) включаются через arithmetic_host.py --loops. Для проверки выполнить `python3 -S loops_check.py --smoke`. [Время исполнения](../trials/replacements/native/B4.md) проверено отдельно.

[Проверка сложения](ADD.md) в циклах не дала оснований менять генератор.

[Вызовы по значению](CALLS.md) включаются через arithmetic_host.py --calls. Для проверки выполнить `python3 -S calls_check.py --smoke`.

[Повторный выпуск с вызовами](CYCLE.md) — emit_host.py --calls, проверка `python3 -S cycle_check.py`.

[Строки](VIEWS.md) — arithmetic_host.py --views, проверка `python3 -S views_check.py --smoke`.

[Сборка со строками](VIEW_CYCLE.md) — emit_host.py --views, проверка `python3 -S cycle_check.py --views`.

[Чтение массива](READERS.md) — arithmetic_host.py --readers, проверка `python3 -S readers_check.py --smoke`.

[Установка с читателями](READER_CYCLE.md) — emit_host.py --readers, проверка `python3 -S cycle_check.py --readers`.

[Передача общих ссылок в смешанной сборке](FORWARD_CYCLE.md) — emit_host.py --forward, проверка `python3 -S cycle_check.py --forward`.

[Исключительные параметры и запись элемента](STORE.md) — arithmetic_host.py --stores, проверка `python3 -S store_check.py --smoke`.

[Смешанная сборка с записью в массив](STORE_CYCLE.md) — emit_host.py --stores, проверка `python3 -S cycle_check.py --stores`.

[Явный повторный заём массива](REBORROW.md) — arithmetic_host.py --reborrow, проверка `python3 -S reborrow_check.py --smoke`.

[Процедуры и сортировка массива вызовов](PROCEDURE.md) — arithmetic_host.py --procedures, проверка `python3 -S procedure_check.py --smoke`.

[Добавление элемента в заимствованный кадр](PUSH.md) — arithmetic_host.py --push, проверка `python3 -S push_check.py --smoke`.

[Смешанная сборка с процедурами и push](PUSH_CYCLE.md) — emit_host.py --push, проверка `python3 -S cycle_check.py --push`.

[Повторный выпуск всех тел функций](WHOLE.md) — emit_host.py --places, проверка `python3 -S places_check.py --smoke`.

Границы последнего шага описаны в [проверке полей и срезов](PLACES.md). Исправление для [пустого среза](EMPTY_VIEW.md) действует и в штатном C11. После начального шага можно [повторить выпуск без Python](repeat_whole.sh). Для [сверки поколений генератора](FIXED_POINT.md) выполнить `bash fixed_point.sh`.

Для [независимых проверок B5](CORPUS.md) выполнить `bash fixed_point.sh --corpus`. Дополнительный запуск с `B5_SANITIZE=1` инструментирует три новых примера.

Повторная проверка [координат B4](DIAGNOSTICS.md) — `bash fixed_point.sh --diagnostics`. Проверка [переносимого комплекта](KIT.md) — `bash kit_check.sh`. После правок генератора используйте [новые хеши](DIAGNOSTICS.md#повторный-выпуск). См. [приём программ](ADMITTED.md), [проверку команд](CLI_REPLAY.md), [цену сообщения](DRIVER_COST.md) и [граничные случаи](PROFILE.md).

В [аудите допуска](ADMITTED.md) штатная Nova и две реализации C11 проверяют все разные тексты, принятые комплектом. Состояние двух массивов после выполнения программ и остановок проверяет [loan_exec.py](LOAN_EXEC.md).

В тест переносимого генератора включены [четыре случая проверки памяти](LOAN_CONTROLS.md) (`python3 -S loan_exec.py КАТАЛОГ_КОМПЛЕКТА --quick`) и [28 пар у границы подъязыка](PROFILE.md) (`python3 -S profile_check.py КАТАЛОГ_КОМПЛЕКТА/emit`). Для 242 примеров `--diagnostics` до сборки сверяются [независимые координаты и хеши](LOAN_ORACLE.md).

Для [отдельной проверки происхождения ссылки](ORIGIN.md) выполнить `python3 -S origin_check.py`. Наблюдатель использует связи имён B4 без изменения допуска. На одинаковом корне первая ошибка может различаться.

Для [приоритета ошибок в прямых функциях](PRECEDENCE.md) выполнить `python3 -S precedence_check.py`, сравнение с прежним наблюдателем — `python3 -S precedence_check.py --baseline`. Дополнительная проверка изменённых текстов — `python3 -S precedence_edits.py`. Для обоих стендов доступен `--sanitize`. Эти проверки отделены от допуска B4.

[Анализатор ветвей](FLOW.md) на Nova воспроизводит 23 из [32 контрольных примеров](BRANCH.md). Остальные девять содержат перемещения владельца. Проверка — `python3 -S flow_check.py`. Проход также собирается через автономный комплект B4.

[Перемещения владельца массива](MOVES.md) в отдельном проходе, включая E_MOVE с несколькими местами. Получены все 32 контрольных ответа. Проверка — `python3 -S move_check.py`.

Для [проверки допустимости заёмов, перемещений и возвращаемых ссылок](ADMISSION.md) выполнить `bash fixed_point.sh --admission`. Разметка ожидаемых решений проверяется штатным Python до первой сборки.
