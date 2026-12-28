# Как проверить повторяемость на тех же входах

[План](REPEAT_PLAN.md) · [Чувствительность](SENSITIVITY.md) ·
[Исходная длина](REPLAY_METHOD.md) · [Две базы C](TRANSFER_METHOD.md)

Из compiler/versus_c/digitlocal на Python 3.10+ без -O. Первые четыре
команды проверяют архивы с реконструкцией расписаний и программ.
Затем сравниваем описания окружения и полные файлы входных параметров,
контрольные суммы исходников, решений, единиц трансляции, объектов,
ELF и их размеры, роли в каждом раунде. Тем самым исключается смена
входных данных, порядка или бинарного кода между запусками.
Разовые времена выпуска объекта при этом могут различаться.

Ниже 0 означает исходный запуск, 1 — повторный. Учитываются пики обеих
сторон во всех парах. В строках для каждого порога идут числа зачётов
при первом и втором запуске, размер пересечения, затем цена одного
зачёта в пересечении по группам без позиций и с позициями. При нуле
зачётов цена не определена. По каждому тексту в пересечении должны
пройти оба запуска. После changes показаны все изменившие вердикт
тексты. Метрика при двух запусках остаётся оценкой одинаковых сдач.
Числитель не удваивается.

```sh
set -e
python3 -BS replay.py
python3 -BS transfer.py
python3 -BS replay.py --root again/replay
python3 -BS transfer.py --root again/transfer
python3 -BS - <<'PYTHON'
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median

def table(root, name):
    with (root / (name+".csv")).open() as f:
        return list(csv.DictReader(f))

def read(name, part, check):
    path = Path(name) / part
    env = json.loads((path / "env.json").read_text())
    del env["hashes"]
    builds = [tuple(row[k] for k in ("cc", "task", "mode", "source", "trace", "unit",
               "object_hash", "object_size", "object_text", "binary", "size", "text"))
              for row in table(path, "builds")]
    schedule = [tuple(row[k] for k in ("round","position","cc","task","order","app","ref","flip"))
                for row in table(path, "timing")]
    key = env, builds, (path / "inputs.csv").read_bytes(), schedule
    if check is not None:
        assert key == check
    return key, table(path, "timing")

for experiment in ("replay", "transfer"):
    data = defaultdict(list)
    peaks = defaultdict(int)
    for part in ("first", "repeat"):
        initial, old = read(experiment, part, None)
        _, new = read(Path("again") / experiment, part, initial)
        for run, rows in enumerate((old, new)):
            for r in rows:
                a, b = r["app"], r["ref"]
                cc, t = r["cc"], r["task"]
                data[cc,run,t,part,r["order"],a,b].append(int(r["ns_app"])/int(r["ns_ref"]))
                for side in ("app", "ref"):
                    k = cc, run, t, r[side]
                    peaks[k] = max(peaks[k], int(r["peak_"+side]))
    for cc in ("gcc", "clang"):
        for run in (0, 1):
            control = [median(v) for (c,i,_,_,_,a,b),v in data.items() if (c,i)==(cc,run) and a==b]
            print(experiment, cc, run, "noise", sum(not .95<=x<=1.05 for x in control), len(control))
        for mode in (("local", "window") if experiment=="replay" else ("local",)):
            runs = [{t+str(i): (max(median(v) for (c,j,u,_,_,a,b),v in data.items()
                       if (c,j,u,a)==(cc,r,t,mode+str(i)) and b in ("c", "record")),
                       peaks[cc,r,t,mode+str(i)]) for t in ("S","T") for i in range(6)}
                    for r in (0,1)]
            for r, scores in enumerate(runs):
                print(experiment, cc, mode, r, "worst", round(max(x[0] for x in scores.values()),6),
                      "peak", max(x[1] for x in scores.values()))
            for limit in (1.05, 1.10, 1.25):
                a, b = [{p for p, (m,h) in run.items() if m<=limit and h<=32768} for run in runs]
                n = len(a & b)
                prices = [round(cost/n,2) if n else None for cost in (15085,15342)]
                print(experiment, cc, mode, limit, len(a), len(b), n, prices, "changes", *sorted(a^b))
PYTHON
```

## Новый запуск

Требования к инструментам и окружению из [первого пересчёта](REPLAY_METHOD.md).
Те же CPU 0, ABI, частные варианты, версии и параметры. На другой
машине для сравнения нужно также пересобрать исходные серии и контроль
[двух форм C](MISS_METHOD.md) в отдельных каталогах. Передать пути
через --replay и --miss в transfer.py. Ниже для той же машины и тех же
путей к старым данным. Замеры проводить последовательно, при отсутствии
другой нагрузки от проекта, без санитайзеров. Для первого прогона и
повтора не смешивать архивы, в блоке сверки заменить again новым путём.

```sh
set -eu
ulimit -c 0
python3 -BS replay.py --verify
python3 -BS replay.py --sanitize
python3 -BS transfer.py --verify
python3 -BS transfer.py --sanitize
out=$(mktemp -d)
mkdir "$out/replay" "$out/transfer"
python3 -BS replay.py --new "$out/replay/first"
python3 -BS replay.py --new "$out/replay/repeat" --second
python3 -BS replay.py --root "$out/replay"
python3 -BS transfer.py --new "$out/transfer/first"
python3 -BS transfer.py --new "$out/transfer/repeat" --second
python3 -BS transfer.py --root "$out/transfer"
```
