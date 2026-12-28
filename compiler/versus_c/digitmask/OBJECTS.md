# Выбор слагаемых и команды загрузки

Из compiler/versus_c/digitmask выполнить без сборки

```sh
python3 -BS footprint.py
```

[Пересчёт](footprint.py) сверяет записи из instructions.json с двумя
[сериями](TIMING.md), восстанавливает программы, порядок пар, контроль
и проверку порогов [плана](PLAN.md). Проверяются хеши выдачи и объектов,
состав приложений и контрольная сумма наблюдений. Инструкции взяты из
отдельных work.o, без драйвера и линковки. Размер кода — сумма .text
и .text.* этих объектов в байтах. Словари symbols содержат частоты
мнемоник GNU objdump по всем символам, включая solve и, если есть,
fn_work. Считаются все вхождения в листинге, в том числе в хвостах,
повторённых телах, открытом окне и запасном проходе. В all входят
также выравнивание и холодные пути. Группа gather включает префиксы
vpgather и vgather, группа vperm — все операции с этим префиксом.
Точные версии компиляторов хранятся в env.json, версия objdump
в instructions.json. Ни одно статическое число не показывает,
сколько команд исполнилось или сколько циклов они заняли.

Для пересборки взять оба каталога из инструкции [измерителя](TIMING.md)
и те же GCC, Clang и GNU Binutils в PATH

```sh
python3 -BS footprint.py --new "$out/instructions.json" --first "$out/first" --repeat "$out/repeat"
python3 -BS footprint.py --archive "$out/instructions.json" --first "$out/first" --repeat "$out/repeat"
```

В каждом случае отдельный work.c с тем же именем и аргументами, что
и в сериях измерителя. Объект не включается в репозиторий. Для проверки
сохранённого хеша листинга требуется такая пересборка и сравнение
команды, версии и полей dump между новым и прежним файлом.

## Основной цикл S

На GCC 14.2 при повторной сборке с -fopt-info-vec-optimized для строки
133 у обеих версий Nova сообщена векторизация по 64 и 32 байта. У Clang
19.1.7 с -Rpass=loop-vectorize в обоих случаях 8 элементов с чередованием
по 4. При добавлении отчётов хеши всех 12 объектов остались прежними.

На GCC в fn_work смещения 0x230…0x2a6 (окно) и 0x240…0x2c5 (маска)
соответствуют циклу с шагом указателя 128 байт. У окна сравнение
даёт маску, kmovw и kshiftrw готовят её части для четырёх vpaddq
под масками. У варианта с nv_take одна vmovdqa32 с маской и занулением
выдаёт вектор единиц и нулей. Две vpmovzxdq расширяют части вектора
перед сложением счётчика. Остались две vpmovsxdq для знаковых слагаемых.
Изменились также смещение цикла, распределение регистров и порядок
команд. Эти наблюдения подсказывают следующий опыт с локальным
счётчиком, но не устанавливают причину потери времени.

Для проверки из compiler/versus_c/digitmask с указанными версиями
инструментов выполнить в том же окружении, что и замеры. На другой
машине ожидаемо могут отличаться отпечатки объектов и листингов.

```sh
python3 -BS - <<'PY'
import os, json, subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory
import footprint as f
with TemporaryDirectory() as work:
    root = Path(work)
    inputs = f.timing.sources()
    for row in json.loads(f.ARCHIVE.read_text())["rows"]:
        cc, task, mode = (row[k] for k in ("cc", "task", "mode"))
        c, _ = f.timing.generate(inputs[task, mode], mode)
        unit = c if mode == "c" else c + f.rt.native.bridge(task)
        assert f.digest(unit) == row["unit"]
        (root / "work.c").write_text(unit)
        report = "-fopt-info-vec-optimized" if cc == "gcc" else "-Rpass=loop-vectorize"
        print(cc, task, mode, flush=True)
        sp.run([cc, *f.rt.FLAGS, report, "-c", "work.c", "-o", "work.o"],
               cwd=root, check=True)
        assert f.digest((root / "work.o").read_bytes()) == row["object_hash"]
        asm = sp.check_output(f.DUMP, cwd=root, env=dict(os.environ, LC_ALL="C"))
        assert f.digest(asm) == row["dump"]
        if cc == "gcc" and task == "S" and mode != "c":
            print(asm.decode())
PY
```
