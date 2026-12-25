# B4. Смена всех файлов контрольного среза и порядка хеширования

25 декабря 2026 года по UTC. После [проверки коротких правок и памяти](LET_SEQUENCE.md) `2839949` на базе [#293](https://github.com/avlbel/nova/pull/293) `317af35`. Гипотеза — одинаковые ответы сохранятся на всех 129 файлах среза `5e808c3` в режимах проверки и компактной сводки, в том числе при смене PYTHONHASHSEED между отдельной командой и загруженным процессом. Два порядка по два цикла с возвратом к первому входу. При любом различии статуса или потоков остановиться и сохранить пример. Это дополнительная сверка корректности. Времена и память не сопоставляются.

## Команда из compiler/bootstrap

```bash
python3 -S - <<'PY'
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import host, let_host, let_sequence as seq, let_cli, snapshot_ref

docs = list(snapshot_ref.files(let_cli.BASE, 129))
inputs = [(text, flags, None) for _, text in docs
          for flags in (("--check",), ("--inspect", "--compact-json"))]
stock = None
with TemporaryDirectory() as work:
    for key in ("python", "gcc", "clang"):
        folder = Path(work) / key
        if key == "python":
            host.build(folder, None)
        else:
            let_host.build(folder, key)
        env = dict(os.environ, PYTHONHASHSEED="0")
        expected, codes = [], Counter()
        for text, flags, _ in inputs:
            (folder / "sample.nova").write_text(text)
            code, status, out, err = seq.cli.execute(folder, flags, env)
            codes[code] += 1
            expected.append((status, out, err))
        print(key, sorted(codes.items()), flush=True)
        if stock is None:
            stock = expected
        assert stock == expected and "E_B4" not in codes
        for shuffled, seed in ((False, "1"), (True, "29448")):
            seq.verify(folder, dict(env, PYTHONHASHSEED=seed), inputs, expected, key, shuffled, 2)
PY
```
