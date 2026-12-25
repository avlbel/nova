# B3 и B4. Подключение пакетной проверки и привязок из условий

24 декабря 2026 года по UTC. После [#275](https://github.com/avlbel/nova/pull/275) `19ebb43`. [План](INSTALL_PLAN.md) `c7b534b`, тесты `a5077e1`, подключение `18d426e`. Два независимо выбираемых инструмента в compiler/bootstrap. Штатный nova01.py не менялся.

Для исторической сверки файлов установки использовать `09e64ca`. В [следующей версии](WIDE.md) изменены общие исходники Python.

## Как воспользоваться

Из compiler/bootstrap. Пакет можно запускать из клона без отдельной сборки. Для работы на копии с --guards нужны Linux x86-64, CPython 3.12 с заголовками и GCC или Clang.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 -S emit_host.py "$out/compiler" --guards --cc gcc
python3 -S "$out/compiler/nova01.py" --library --check ../generalization/tree.nova
python3 -S series.py check ../examples/v01/choose.nova ../generalization/tree.nova
cp series.py "$out/compiler/"
python3 -S "$out/compiler/series.py" inspect ../examples/v01/choose.nova ../generalization/tree.nova
```

- **--guards** — ключ [сборщика](emit_host.py). Взаимоисключающий с остальными профилями, включая --places. Первые две команды создают установку в новом каталоге и проверяют программу с условным чтением из Store. [Прежняя команда опыта](GUARD_HOST.md) guard_host.py теперь вызывает ту же общую функцию. Обычная установка --places сохраняет прежний отказ. В новом профиле условные привязки работают как самостоятельные члены верхней конъюнкции в if и while. При вложенных привязках вне этой области возможен E_B4. Автоматического повтора через другую установку нет. [Автономный комплект](KIT.md) по-прежнему не компилирует эти программы со Store.
- **series.py** — отдельный запуск для 1–16 библиотек в одном режиме, check или inspect. В клоне использует штатный компилятор, в каталоге установки — соседний nova01.py. Путь может повторяться, каждый файл читается заново. Поля каждой строки JSON — source, status, stdout, stderr. Выход драйвера 0 означает завершение передачи. Для заключения об успехе проверьте число ответов, порядок, все имена и каждое поле status. При ошибке исходника последующие запросы продолжат работу. Неверный режим и нарушение лимита отклоняются до первого запроса с кодом 2. Нет произвольных опций, запуска пользовательских программ, записи через -o, общего дерева или фонового сервера.
- Вариант [collect](SERIES.md) вызывает сборщик циклических ссылок после каждой записи. Это снижает пик на повторных больших входах, не устанавливая жёсткий предел памяти и времени. Использовать для заранее известных файлов одного пользователя. Отдельный процесс для каждой границы доверия остаётся необходимым. Для одного файла заметной выгоды нет. Упаковка сводок [увеличивает объём контекста](SERIES_TOKENS.md), если передавать её агенту как есть.

## Проверки после подключения

До изменения оба новых теста падали. Сборщик не знал --guards, в контроле с отключённой автоматической сборкой не было явных сборок. После изменения несовместимые флаги отклоняются, --guards на tree выдаёт точную сводку и на три файла приходится три полные сборки циклов. Обычный --places и проверка ограничений списка также покрыты тестами. Из корня `bash scripts/cloud.sh test` на `18d426e` — 940 тестов, все прошли. В другой рабочей копии на `ecc8af6` совпали и результаты выполнения команд из этого отчёта для 123 путей, и все три [подсчёта токенов](SERIES_TOKENS.md).

[Сверка файлов](install_check.py) строит пять установок и заново готовит временные и инструментированные копии для памяти. Для обеих исторических серий совпадают имена и контрольные суммы всех установленных файлов в соответствующих каталогах сборки, включая исполняемый генератор. При смене каталога отличается только emit из-за путей к C-файлам в проверках assert. Именно поэтому при повторении без --exact разрешено только это различие. Конструкции парсера, его модуль, адаптеры, скрипты, C генератора и установленные файлы компилятора должны совпадать и при смене каталога. Текущий series.py совпадает по байтам с ранее измеренным collect.py. Старый вариант без принудительной сборки воспроизводится только в частных копиях стенда.

Из compiler/bootstrap в той же среде и с теми же версиями инструментов, что в [сравнении установок](GUARD_HOST.md). В другом окружении компилятор C может дать другие байты. Флаг --exact guard или --exact series дополнительно требует тот же emit для указанной серии. Для строгого повтора нужна исходная директория соответствующего опыта. Протоколы назначения имён, проверки установки и обработки серий сопоставлялись с сохранёнными данными. Обе проверки --exact выполнены отдельно, каждая в своей директории.

```bash
set -euo pipefail
out=$(mktemp -d)
PYTHONHASHSEED=0 python3 -S install_check.py
python3 -S guard_cli.py > "$out/cli"
python3 -S guard_cli.py --sanitize > "$out/san"
cat "$out/cli" "$out/san" | cmp - diagnostic-results/guard-cli.txt
python3 -S series_check.py | cmp - diagnostic-results/series.txt
python3 -S guard_time.py --match guard-results
python3 -S series_time.py --match series-results
```

CLI повторно проверен на 120 текстах и целевых случаях. Инструментирование GCC и Clang ASan/UBSan относится к целевым случаям и C-модулям, CPython без инструментирования. На 120 файлах в двух режимах и обоих порядках пакетные ответы вновь равны отдельным командам. Измеренное до подключения время относится к тем же установленным файлам. Проверка переноса не является независимым повторным замером времени.

## Дополнительная сверка настоящего дерева

В `18d426e` есть ещё три файла .nova помимо закреплённых 120. Первоначальные файлы не изменились. На всех 123 путях в check и inspect при разбивке по 16 совпали байты ответов штатной и обеих новых установок. В каждом режиме 79 успехов, 31 E_TYPE, 11 E_UNKNOWN, два E_SYNTAX. Три добавленных фрагмента bootstrap по отдельности дают E_TYPE у всех. На полном тексте парсера с зависимостями 6 успешных сравнений, включая C, сводку и --opt-ir. [Протоколы GCC и Clang совпали](diagnostic-results/installed-current.txt).

Чтобы воспроизвести на этой ревизии, заменить gcc на clang для второй сборки.

```bash
python3 -S - gcc <<'PY'
from collections import Counter
import csv, json, shutil, subprocess as sp, sys, tempfile
from pathlib import Path
import guard_patch, order_check

root = Path.cwd().parents[1]
known = {r["path"] for r in csv.DictReader(open("diagnostic-results/refs-corpus.csv"))}
current = sp.check_output(["git", "ls-files", "*.nova"], text=True, cwd=root).splitlines()
extra = sorted(set(current) - known)
assert [Path(p).stem for p in extra] == ["guard_bind", "record_roots", "report_paths"]
print("extra", extra)
with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    build = [sys.executable, "-S", "emit_host.py", "--guards", "--cc", sys.argv[1]]
    sp.run([*build, folder/"new"], check=True, stdout=sp.DEVNULL)
    shutil.copyfile("series.py", folder/"new/series.py")
    combined = folder / "assembled.nova"
    combined.write_text(guard_patch.extend(order_check.program()))
    paths = [root / p for p in extra] + [combined]
    for path in paths:
        tag = []
        for flags in (["--check"], ["--inspect"], ["--emit-c"], ["--inspect","--partial"],
                      ["--inspect","--opt-ir"], ["--emit-c","--opt-ir"]):
            refs = []
            for entry in ("../nova01.py",folder/"new/nova01.py"):
                cmd = [sys.executable,"-S",entry,"--library","--diagnostics=json",*flags,path]
                run = sp.run(cmd, capture_output=True, timeout=60)
                assert run.returncode in (0,1)
                refs.append((run.returncode,run.stdout,run.stderr))
            assert refs[0] == refs[1], (path,flags)
            code = json.loads(run.stderr)["code"] if run.returncode else "ok"
            if path == combined:
                assert code == "ok"
            tag.append(code)
        print(path.name,*tag,flush=True)
    for mode in ("check","inspect"):
        counts=Counter()
        for start in range(0,len(current),16):
            files=current[start:start+16]
            outs=[]
            for script in (Path.cwd()/"series.py",folder/"new/series.py"):
                result=sp.run([sys.executable,"-S",script,mode,*files],cwd=root,capture_output=True,timeout=60)
                assert result.returncode==0 and not result.stderr
                outs.append(result.stdout)
            assert outs[0]==outs[1]
            for p,r in zip(files,map(json.loads,outs[0].splitlines()),strict=True):
                assert r["source"]==p
                counts[json.loads(r["stderr"])["code"] if r["status"] else "ok"]+=1
        print(mode,len(current),dict(counts),flush=True)
PY
```
