# Что нужно при сборке, а что остаётся при запуске

21 декабря 2026 года по UTC. База `40e2893` после [#137](https://github.com/avlbel/nova/pull/137), [условия](FILES_PLAN.md) `e743abc`. D85. Отдельная проверка зависимостей без замера времени. Взяты первые версии двух задач из [серии задержки](STACK_COST.md). Владелец и версия с циклом сгенерированы тем же стендом, включая различение кода выхода после правки.

**В новом клоне смогли собрать и запустить обе программы с пустым PATH.** В каждом из четырёх запусков сборки только Python и LLD. У LLVM 19 оба хеша ELF совпали с [архивом](stack_cost/builds.csv), хотя теперь используется системный Python 3.13.5 вместо 3.12.14. У LLVM 17 байты stack_loop те же, owner отличается. В каждом случае программа вернула 0. На машине установлены компиляторы C. Проверка не имитирует полностью отдельную ОС без пакетов разработки.

## Состав

| Этап | Наблюдение |
|---|---|
| Файлы Nova | Единый набор в четырёх трассах, 20 файлов Python и [runtime01.h](../../runtime01.h), 213 849 байт в клоне с LF. Повтор из отдельного дерева только с этими файлами дал 4/4 побайтовых совпадения. Это достаточный набор для этих входов. |
| Генерация | Системный Python со стандартной библиотекой без site, libLLVM 19 либо 17, далее отдельный LLD 19.1.7. Через execve внешние cc, GCC, Clang и ассемблер не запускались. |
| Компоновка | В том числе Scrt1.o, crti.o, crtn.o, сценарий libc.so, libc_nonshared.a, libc.so.6, ld-linux-x86-64.so.2. Одного файла libc.so.6 для текущего драйвера недостаточно. |
| Готовая программа | Единственный DT_NEEDED у четырёх ELF — libc.so.6. PT_INTERP указывает на `/lib64/ld-linux-x86-64.so.2`. В openat при запуске видны кеш загрузчика и libc. Ни LLVM, ни Python, ни внешние команды для этих входов не потребовались. |

**Две скрытые зависимости.** В [проверке Nova](../../nova01.py) при построении C читается заголовок. В отдельной копии без runtime01.h сборка прерывается с именем файла и оставляет прежний ELF. При недоступном LLD все четыре попытки тоже сохранили прежний результат. Установленный LLD сам имеет DT_NEEDED на libLLVM.so.19.1. Поэтому даже при выборе libLLVM 17 в общей трассе видны обе версии. Выбор одного согласованного комплекта уменьшает объём.

| Вариант на этой системе | Файлы libLLVM и LLD, байт |
|---|---:|
| LLVM 19 + LLD 19 | 129 673 080 + 5 634 096 = 135 307 176 |
| LLVM 17 + LLD 19 с LLVM 19 | 124 311 400 + 135 307 176 = 259 618 576 |

Это суммы длин указанных файлов на диске без упаковки. Вне подсчёта Python, стандартная библиотека, glibc и прочие зависимости. В трассах сборки также встречаются libstdc++, libgcc_s, libz3, libxml2, libffi, libedit, libbsd, libmd, libtinfo, libexpat, libbz2, liblzma, libzstd, libz, libm. Список наблюдаемых открытий не доказывает необходимость каждой библиотеки при другой сборке инструментов. Права на распространение, обновления, выбор системной библиотеки и портируемость требуют отдельного решения. Никакие двоичные файлы не распространяются.

## Воспроизведение

Новый клон указанного SHA, без pyc проекта. Из `compiler/versus_c/llvm01` в Bash на Debian x86-64, настроить [переменные](README.md#применение-и-воспроизведение) для LLD и LLVM 19, установить также libLLVM 17 для второй конфигурации. Нужны strace с декодированием дескрипторов и GNU binutils для диагностики. Не применять следующий сбор трасс к недоверенному дереву. Не публиковать необработанные логи с локальными путями. Все записи ниже идут во временный каталог.

```bash
set -eu
out=$(mktemp -d)
export out
export LLD NOVA_LLVM_LIB
/usr/bin/python3 -BS - <<'PY'
from stack_cost import source
from pathlib import Path
import os
for task in ("owner", "stack_loop"):
    (Path(os.environ["out"]) / (task + ".nova")).write_text(source(task, 0))
PY
for v in 19 17; do
    lib="/usr/lib/x86_64-linux-gnu/libLLVM-$v.so"
    for t in owner stack_loop; do
        exe="$out/$t-$v"
        env -i PATH= LLD="$LLD" NOVA_LLVM_LIB="$lib" LC_ALL=C \
            /usr/bin/strace -f -qq -yy -s 4096 -o "$exe.trace" \
            -e trace=execve,execveat,openat,open /usr/bin/python3 -BS \
            build.py --array-stack "$out/$t.nova" -o "$exe"
        env -i PATH= /usr/bin/strace -f -qq -yy -s 4096 -o "$exe.run" \
            -e trace=execve,execveat,openat,open "$exe"
        readelf -d "$exe" | grep NEEDED
        sha256sum "$exe"
    done
done
/usr/bin/python3 -BS - <<'PY'
from pathlib import Path
import csv, hashlib, os, re, shutil, subprocess as sp
out = Path(os.environ["out"])
root = Path.cwd().parents[1]
files = set()
for log in sorted(out.glob("*.trace")):
    text = log.read_text()
    assert re.findall(r'execve\("([^"]+)"', text) == ["/usr/bin/python3", os.environ["LLD"]]
    assert "execveat(" not in text and "detached" not in text
    opened = {Path(p) for p in re.findall(r" = \d+<(/[^>]+)>", text) if Path(p).is_file()}
    local = {p.relative_to(root) for p in opened if p.is_relative_to(root)}
    assert not files or files == local
    files = local
    print(log.name, sorted(p.name for p in opened if p.parent.name == "x86_64-linux-gnu"))
tree = out / "small"
for f in sorted(files):
    (tree/f).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root/f, tree/f)
print(len(files), sum((root/f).stat().st_size for f in files), *sorted(files))
driver = tree / "versus_c/llvm01/build.py"
with open("stack_cost/builds.csv") as f:
    refs = {r["task"]: r["binary"] for r in csv.DictReader(f)
            if (r["edit"], r["tool"], r["method"]) == ("0", "llvm", "actual")}
for v in (17, 19):
    env = dict(PATH="", LLD=os.environ["LLD"], LC_ALL="C",
               NOVA_LLVM_LIB=f"/usr/lib/x86_64-linux-gnu/libLLVM-{v}.so")
    for t in ("owner", "stack_loop"):
        cmd = ["/usr/bin/python3", "-BS", driver, "--array-stack", out/(t+".nova"), "-o", out/"check"]
        sp.run(cmd, check=True, env=env, cwd=out)
        binary = (out/"check").read_bytes()
        assert binary == (out/f"{t}-{v}").read_bytes()
        if v == 19:
            assert hashlib.sha256(binary).hexdigest() == refs[t]
        sp.run([out/"check"], check=True, cwd=out, env={"PATH": ""})
        bad = sp.run(cmd, env=dict(env, LLD=str(out/"missing")), cwd=out, capture_output=True)
        assert bad.returncode and b"missing" in bad.stderr and (out/"check").read_bytes() == binary
print("matched 4, missing LLD preserved 4")
PY
readelf -d "$LLD" | grep NEEDED
stat -Lc '%s %n' /usr/lib/x86_64-linux-gnu/libLLVM-{17,19}.so "$LLD"
for exe in "$out"/{owner,stack_loop}-{17,19}; do
    readelf -l "$exe" | grep 'program interpreter'
    grep 'openat' "$exe.run"
done
cp -r "$out/small" "$out/noheader"
mv "$out/noheader/runtime01.h" "$out/noheader/runtime01.h.hidden"
if env -i PATH= LLD="$LLD" NOVA_LLVM_LIB="$NOVA_LLVM_LIB" \
    /usr/bin/python3 -BS "$out/noheader/versus_c/llvm01/build.py" \
    --array-stack "$out/stack_loop.nova" -o "$out/check" 2>"$out/err"
then exit 1
fi
grep runtime01.h "$out/err"
cmp "$out/check" "$out/stack_loop-19"
```

Сценарий смотрит только на успешные открытия существующих файлов, видимые в трассах выбранных программ. Каталоги, отсутствующие пробы, файлы ядра, встроенные ресурсы и виртуальные отображения так полностью не учитываются. Имена функций и модулей при иной программе могут потребовать ещё зависимостей. Полученное дерево использует системную среду той же машины. Приёмка на чистой установке без внешнего C-инструментария остаётся открытой.

Следующий шаг — разделить проверку программы и подготовку текста C так, чтобы прямой путь обходился без runtime01.h. Проверить совпадение диагностики, IR и ELF, а также неизменность обычной сборки C11.
