# B4. Какие страницы можно вернуть системе после правок

25 декабря 2026 года по UTC. Изолированная диагностика Linux, glibc 2.41, CPython 3.12.14. [Первые наблюдения](diagnostic-results/let-modules.txt) `6e93627`. [Расширение](tree.c) освобождает память через PyMem_Free после работы с токенами и таблицами. RSS может включать уже свободные страницы. Гипотеза — часть разницы со штатным Python можно устранить, возвращая такие страницы системе.

* Три установки. Для каждой два новых процесса с одним и тем же дополнительным импортом и 48 короткими, 48 расширенными и 48 короткими циклами в чередующемся порядке. Проверить ответы против новых команд. После последнего ответа снять RSS до и после gc.collect(). Только во втором процессе затем вызвать malloc_trim(0). В обоих процессах повторить пробу. Вызов только из измеряющего кода после всей работы, без вмешательства в сборку. Не менять переменные распределителя.
* Подтверждение — падение после malloc_trim больше чем на 1024 КиБ у каждой сборки B4, превосходящее соответствующее падение у Python хотя бы на 1024 КиБ и абсолютное изменение в своём контроле. При расхождении ответов остановиться. Даже положительный результат не доказывает отсутствия утечки и не определяет, каким заявкам принадлежали возвращённые страницы. Цена вызова здесь не проверяется.

## Команда из compiler/bootstrap

```bash
python3 -S - <<'PY'
import json, subprocess, sys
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
        full = list(seq.cycles(22, False, 48))
        payload = json.dumps([[(t, flags) for t, flags, _ in inputs], short + full + short])
        for trim in (False, True):
            prelude = """import gc, ctypes
trim_pages = ctypes.CDLL(None).malloc_trim
trim_pages.argtypes = [ctypes.c_size_t]
trim_pages.restype = ctypes.c_int
"""
            post = """
before = sample()
collected = gc.collect()
after_gc = sample()
status = trim_pages(0) if trim else -1
print(json.dumps([before, collected, after_gc, status, sample()]))
"""
            child = prelude + "trim = " + repr(trim) + "\n" + seq.CHILD + post
            run = subprocess.run([sys.executable, "-S", "-c", child], cwd=folder, env=env,
                                 input=payload.encode(), capture_output=True, timeout=360)
            assert not run.returncode and not run.stderr, run.stderr[-600:]
            lines = iter(run.stdout.splitlines())
            windows = []
            for part in (short, full, short):
                for indices in part:
                    for i in indices:
                        j, status, out, err = json.loads(next(lines))
                        assert i == j and expected[i] == (status, out.encode(), err.encode()), (key, i)
                    sample = json.loads(next(lines))
                windows.append(sample)
            result = json.loads(next(lines))
            assert next(lines, None) is None
            print(key, trim, json.dumps([windows, result]))
PY
```
