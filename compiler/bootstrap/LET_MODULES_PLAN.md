# B4. Чередование коротких правок и крупных модулей

25 декабря 2026 года по UTC. Дополнение на `6673bd6` после успешной [серии коротких правок](LET_SEQUENCE_PLAN.md). В первой серии медиана RSS выросла на 96–132 КиБ. Гипотеза — это свойство сохранится в пределах прежнего порога при регулярной смене размеров, включая реальные модули разбора. Добавить к 17 сценариям пять недостающих текстов из [разбора импорта](let-warm-results/report.txt). Сверить точные ответы на все шесть с архивом, в том числе E_TYPE у Python и E_B4 у отдельных установок для outside-if.

Оставить прежние порядки, 48 циклов по 23 запроса с возвратом к исходной сводке, сравнение окон 9–16 и 41–48. При расхождении хотя бы одного ответа остановиться. Рост медианы RSS больше 8192 КиБ или числа дескрипторов хотя бы в одном процессе требует разбора. Зафиксировать также максимум среди проб после циклов. Не измерять время. Это проверка чувствительности к размеру, выводы о пике памяти внутри вызова по этим пробам невозможны.

## Команда из compiler/bootstrap

```bash
python3 -S - <<'PY'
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
        for shuffle in (False, True):
            seq.verify(folder, env, inputs, expected, key, shuffle, 48)
PY
```
