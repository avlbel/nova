# Nova

**Nova — исследовательский проект системного языка для программирующих агентов.** [Проект спецификации 0.1](SPEC-0.1.md) описывает целевой язык, управление памятью и анализ последствий правки. Часть языка уже поддерживает [компилятор Nova 0.1](compiler/NOVA01.md).

[Настройка Codex Cloud и первый запрос](CLOUD.md)

Расширение `.nova` закреплено за системным языком. Для VS Code доступна [локальная подсветка Nova 0.1](editors/vscode/README.md).

Для разработки компилятора доступны [сборка с парсером на Nova](compiler/bootstrap/TREE.md), [вариант с разрешением имён](compiler/bootstrap/BOUND.md) и [сборка с порядком проверки функций на Nova](compiler/bootstrap/SCHEDULE.md). Они разбирают собственный исходник. В [опытной сборке B4](compiler/bootstrap/WHOLE.md) генератор C11 на Nova повторно выпускает собственный код и весь модуль разбора. [Поколения 2 и 3](compiler/bootstrap/FIXED_POINT.md) этого генератора совпали побайтно. Для начальной сборки и штатной компиляции программ Nova 0.1 по-прежнему нужен Python.

[Отдельный комплект B4](compiler/bootstrap/KIT.md) выпускает библиотеки C11 для подмножества Nova и после первой сборки может пересобрать свой генератор без Python. Доступны [сообщения для агента](compiler/bootstrap/DIAGNOSTICS.md) с причинами отказа и байтовыми интервалами. Для всего языка используйте штатную команду ниже.

## Запуск Nova 0.1

В [обзоре Alpha](compiler/alpha/STATUS.md) собраны способы сборки, ограничения, проверки на независимых агентах и сравнения с ручным C.

### Установка команды nova

Из корня клона на Linux x86-64 с Python 3.10+ и cc можно
[установить комплект Alpha](compiler/alpha/INSTALL.md) в новый
каталог. Он включает примеры, инструкцию и компилятор на Python.

```bash
tmp=$(mktemp -d)
python3 -EBS scripts/install_alpha.py "$tmp/nova-kit"
export PATH="$tmp/nova-kit/bin:$PATH"
nova --stream "$tmp/nova-kit/examples/wc.nova" -o "$tmp/count"
printf 'a b\r\nc' | "$tmp/count"  # 1 3 6
```

Команда export действует в этой оболочке. Можно также запускать
компилятор прямо из дерева.

### Потоковые утилиты

[Приёмка Alpha](compiler/alpha/clients/ACCEPT.md) подтвердила
работу обеих установок на проверенных входах. Счётчик слов и
фильтр CRLF пока не достигли целевого времени 1,10 к ручному C.

Для эксперимента Alpha на Linux x86-64 с Python 3.10+ и cc
можно [собрать утилиту](compiler/alpha/CLI.md) без ручной дописки C.

```bash
cd compiler
tmp=$(mktemp -d)
python3 -BS nova01.py --stream alpha/wc.nova -o "$tmp/count"
printf 'a b\r\nc' | "$tmp/count"  # 1 3 6
```

[Счётчик](compiler/alpha/wc.nova) и [фильтр](compiler/alpha/crlf.nova)
используют один и тот же драйвер. Обычная программа по-прежнему
начинается с функции main.

### Потоковая сборка без Python

После получения комплекта owner можно [установить nova-stream](compiler/alpha/STREAM.md)
и собирать обе утилиты без Python. Это отдельное подмножество
с проверкой прав на Nova и генерацией C11. Для компиляции программ
остаётся нужен cc.

Для подсказок можно установить [nova-suggest](compiler/alpha/advice/INSTALL.md)
вместе с nova-stream по флагу `--with-advice`. При повторном использовании
перемещённой ссылки команда может предложить точные вставки `&mut `.
Перед выдачей она проверяет исправленную копию.

### Обычная программа

```sh
cd compiler
python3 nova01.py examples/v01/compact.nova -o /tmp/nova-compact
/tmp/nova-compact
```

Пример фильтрует массив и возвращает 0. Нужны Python 3.9+ и компилятор C11. [Поддерживаемые возможности и ограничения](compiler/NOVA01.md).

Для части Nova 0.1 на Linux x86-64 доступен [прямой выпуск LLVM](compiler/NOVA01.md#прямая-сборка-через-llvm). Из каталога `compiler` можно собрать тот же [пример с массивом записей](compiler/versus_c/llvm01/RECORDS.md) или проверить сумму по массиву слов.

```sh
python3 nova01.py --backend llvm --check examples/v01/scores.nova
python3 nova01.py --backend llvm examples/v01/scores.nova -o /tmp/nova-scores
/tmp/nova-scores
python3 nova01.py --backend llvm examples/v01/compact.nova -o /tmp/nova-compact-llvm
/tmp/nova-compact-llvm
```

Для проверки хватает Python 3.10+. Сборке нужны libLLVM 19 или 17, LLD и системные стартовые файлы. Установка отдельного компилятора C для этого пути не требуется. По умолчанию выбран C11.

Для отдельной библиотечной функции на LLVM 19 можно явно запросить [оптимизацию сравнения соседних записей](compiler/NOVA01.md#сравнение-соседних-записей). Проверенные условия и ограничения приведены в [отчёте](compiler/versus_c/llvm01/FIELD_MATRIX.md).

## Как проверить последствия правки Nova 0.1

В `compiler/` запросите сводку [одной функции](compiler/impact/FOCUS.md) командой `python3 -S nova01.py --library --inspect --partial --focus choose examples/v01/choose.nova`. Чтобы увидеть весь модуль, уберите `--focus choose`. Если отсутствует объявление вызываемой функции, [частичная сводка](compiler/impact/PARTIAL.md) может показать независимые факты или путь к отсутствующему имени. Ошибка и ненулевой код возврата сохраняются.

В P3 есть отдельные исследовательские команды для ревью. [Сравнение двух текстов](compiler/impact/README.md) находит возможных потребителей. [Короткий поиск](compiler/impact/witness/README.md) предлагает входы и по запросу показывает значения до и после правки. [Полный обход](compiler/impact/audit/README.md) проверяет все входы 0…2047 для поддерживаемых чистых функций.

Проверить два встроенных примера можно из `compiler/` в Linux с Python 3.10+ и cc с C11. Флаг `--run` компилирует и исполняет локальный C. Используйте его только на доверенных программах.

```sh
python3 impact/witness/probe.py --example double --run --method split --budget 2
python3 impact/audit/verify.py --example late --run
```

Первый пример даёт вход 463 с результатами 15 и 16. Второй показывает перенос ошибки деления на ноль на входе 317. Чтобы оценить, допустима ли разница, нужны требования к программе. См. [состояние исследований](RESEARCH_STATE.md), [план](ROADMAP.md) и [измерения](BENCHMARKS.md).

## Работа над Nova

Начните с [правил работы](AGENTS.md), [архитектуры](ARCHITECTURE.md) и [журнала решений](DECISIONS.md). В каталоге [компилятора](compiler/README.md) есть команды проверки и [примеры Nova 0.1](compiler/examples/v01/). Изменения семантики обсуждаем отдельно от экспериментов с реализацией.

## Архив графового прототипа

Ранний язык с `fn @main()`, его [спецификация](https://github.com/avlbel/nova/blob/0d06538b73ddff7ff14951d13cd63d395c1e3ab8/SPEC.md), [инструменты и тесты](https://github.com/avlbel/nova/blob/0d06538b73ddff7ff14951d13cd63d395c1e3ab8/compiler/README.md) сохранены в постоянной ветке [`archive/graph-prototype`](https://github.com/avlbel/nova/tree/archive/graph-prototype). Для работы над системной Nova архив не нужен. Чтобы открыть прототип отдельно, выполните из корня клона с удалённым репозиторием `origin` следующие команды.

```sh
git fetch origin archive/graph-prototype
git worktree add --detach ../nova-graph FETCH_HEAD
cd ../nova-graph/compiler
python3 novac.py examples/hello.nova -o hello
./hello
```

Для повторения [старых измерений](compiler/README.md#исторические-наборы) из `main` достаточно первой команды, если в клоне нет нужной ревизии.
