# B4. Память после возврата к коротким текстам

25 декабря 2026 года по UTC. После [проверки с модулями](diagnostic-results/let-modules.txt) `6e93627` у расширений рост до 664 КиБ и в последнем окне на 4,8–5,6 тыс. КиБ больше, чем у Python в том же порядке. Гипотеза — основной прирост приходится на первую обработку крупных текстов, после чего RSS стабилизируется, но остаётся выше прежнего даже после возврата к коротким текстам. Отдельно проверить, видно ли это у Python.

На тех же трёх установках и [сценариях](LET_MODULES_PLAN.md) выполнить подряд 48 коротких циклов, 192 расширенных и 48 коротких. Один процесс на установку. Для продления выбран порядок с наибольшим ростом в короткой серии с модулями, чередование прямого и обратного. Сверить каждый ответ с отдельной командой. Сохранить все пробы и медианы восьми последних циклов каждой группы из 48. Заранее считать заметным дальнейший рост RSS свыше 1024 КиБ между концами первых и последних 48 расширенных циклов. Сравнить также последние два окна на коротких входах до и после нагрузки. Для них значим остаток свыше 1024 КиБ. При любой разнице ответов остановиться, при росте дескрипторов или дальнейшем росте выше порога продолжить разбор. Не переносить критерии этой диагностики на приёмку по времени.

## Команда из compiler/bootstrap

```bash
python3 -S - <<'PY'
import hashlib, json, statistics, subprocess, sys
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import host, let_host, let_sequence as seq, let_warm

meta, texts, _ = let_warm.baseline()
inputs = seq.cases()
assert inputs[13][0].encode() == texts["outside-if"]
for name in let_warm.NAMES[1:]:
    inputs.append((texts[name].decode(), ("--check",), "ok"))
assert len(inputs) == 22
env = dict(os.environ, PYTHONHASHSEED="0")
stock = None
with TemporaryDirectory() as work:
    for key in ("python", "gcc", "clang"):
        folder = Path(work) / key
        if key == "python":
            host.build(folder, None)
        else:
            let_host.build(folder, key)
        expected = seq.fresh(folder, env, inputs, stock)
        if key == "python":
            stock = expected
        label = "python" if key == "python" else "new-" + key
        for i, name in zip([13, *range(17, 22)], let_warm.NAMES, strict=True):
            code, status, out, err = meta["docs"][name]["answers"][label]
            assert expected[i] == (status, out.encode(), err.encode()), name
        short = list(seq.cycles(17, False, 48))
        full = list(seq.cycles(22, False, 192))
        schedule = short + full + short
        payload = json.dumps([[(t, flags) for t, flags, _ in inputs], schedule])
        run = subprocess.run([sys.executable, "-S", "-c", seq.CHILD],
                             cwd=folder, env=env, input=payload.encode(),
                             capture_output=True, timeout=360)
        assert not run.returncode and not run.stderr, run.stderr[-600:]
        lines = iter(run.stdout.splitlines())
        digest = hashlib.sha256()
        rss, fds = [], []
        for step, indices in enumerate(schedule):
            for i in indices:
                line = next(lines)
                j, status, out, err = json.loads(line)
                assert i == j and expected[i] == (status, out.encode(), err.encode()), (key, step, i)
                digest.update(line + b"\n")
            size, count = json.loads(next(lines))
            assert size > 0 and count > 0
            rss.append(size)
            fds.append(count)
        assert next(lines, None) is None
        print(key, sum(map(len, schedule)), digest.hexdigest())
        for unit, vector in (("rss_kib", rss), ("fds", fds)):
            values = [statistics.median(vector[n-8:n]) for n in range(48, 289, 48)]
            print(unit, *values, "max", max(vector))
            print("samples", *vector)
PY
```
