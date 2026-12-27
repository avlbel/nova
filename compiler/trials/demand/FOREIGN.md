# Zig и Blood для двух отображений P3

[Реализации](foreign.py) используют константы и формулы ручного C.
В [P, pick C](../pick/oracle.py) на выходе класс `rule(x) / 16`.
В [W, weave B mixed](../weave/oracle.py) на выходе сам `rule(x)`.
Сравнение ограничено входами 0…4095. В W на этом диапазоне
`3 * x + 2 ≤ 12287`. Один вызов на массив, вход и выход не пересекаются.
Проверка отображения дополняет отдельную проверку клиентов Nova.

## Сборка на Linux x86-64

Версии взяты из [сверки](UPSTREAM.md). Оба компилятора доступны через
`PATH`. [Драйвер](../repair/driver.c) и линковка используют GCC 14.2
без LTO. Ни один из трёх режимов не входит в проверку ASan/UBSan.

**Zig 0.17.1.** Варианты `safe` и `fast` используют один исходник с
экспортом `batch` и неизменённый драйвер. В команде ниже для `fast`
заменить `ReleaseSafe` на `ReleaseFast`. Режимы различаются
[проверками безопасности](../../versus_c/zed/BUILD.md). При линковке
W в ReleaseSafe нужен символ `__zig_probe_stack`. Флаг `-fcompiler-rt`
включён во всех четырёх сборках Zig, что влияет на размер и время сборки.

```sh
zig build-obj work.zig -O ReleaseSafe -fPIC -fstrip -fllvm -fcompiler-rt -femit-bin=work.o
cc -O3 -march=native -std=c11 driver.c work.o -lm -ldl -pthread -o app
```

**Blood от Anomaly v0.0.25.** Дистрибутив со store vintage `#e480e909`.
В отдельном каталоге для каждого модуля стенд создаёт пакет `classes`
через `git init -q classes`. Манифест и исходник записывает в этот
пакет. Для `BLOOD_CACHE_DIR` каждый раз выделяет пустой временный
каталог рядом с пакетом. Blood запрещает кэш внутри его рабочего дерева.

```sh
(cd classes && blood build classes --release --emit staticlib --emit-header out.h -o work.a)
cc -O3 -march=native -std=c11 driver.c -Iclasses classes/work.a -lm -ldl -pthread -o app
```

Драйвер подключает сгенерированный заголовок. Вход в поток перед
прогревом и выход после серии вызовов выполняются вне таймера.
Обёртка передаёт два среза в `apply`. Сразу после каждого вызова в том же
потоке она проверяет `blood_last_trap_code()`, затем число записанных
элементов. Обе проверки входят во время вызова. Нулевой результат
[возможен и при остановке](../../versus_c/blood/README.md#срезы-и-остановки).

В записях сборки `ns` охватывает подготовку исходников, компиляцию
объекта или библиотеки, сборку драйвера и линковку. Для Blood сюда также
входят создание пакета и удаление кэша. Глобальный кэш Zig общий.
Поле `size` содержит размер всего исполняемого файла. Поля `source`,
`driver` и `binary` содержат SHA-256 исходника ядра, фактического
текста драйвера и файла `app` соответственно.

## Проверка без записи серии

Из `compiler/` при установленных инструментах выполнить

```sh
python3 -S - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from trials.demand import foreign
from trials.pick import oracle as pick
from trials.repair.native import invoke
from trials.weave import oracle as weave

for m, level, key in (("P", pick.level, "C"), ("W", weave.level, "B")):
    for mode in foreign.MODES:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / (mode + "_" + m)
            foreign.build(folder, m, mode)
            for xs in ([], [0], [1], [4095], [0, 1, 96, 97, 98, 1211, 1621] * 3,
                       list(range(4096)), list(range(4096)) * 8):
                assert invoke(folder / "app", xs)[0] == [level(key, x) for x in xs]
            print(folder.name, "OK")
PY
```
