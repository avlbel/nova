# B4. Проверка генератора при смене каталога

25 декабря 2026 года по UTC. После [#287](https://github.com/avlbel/nova/pull/287) `c6f8554`. На том же окружении сборка в другом каталоге прошла [проверку установки](MEMBER_INSTALL.md) без --exact. В четырёх комплектах B4 отличался только файл emit. У --snapshots и --members хеш этого генератора одинаков для одного C-компилятора. В исходной директории совпадали все 274 файла пяти установок.

В emit остались пути к emit_driver.c и probe_arrays.h. В двух каталогах проверены GCC и Clang. Все четыре варианта генератора выдали одинаковые определения на каждом из шести входов. Повторный выпуск emit из bootstrap.c в новом каталоге дал тот же бинарник, что у новой установки. При подстановке исходного пути через -ffile-prefix-map восстановились оба исходных хеша. Файлы установок не перезаписывались.

## Повторение из compiler/bootstrap

Для сравнения с [эталоном](member-results/host.json) нужны те же версии компиляторов и инструментов. Путь исходной сборки этой серии — /workspace/nova. Подстановка пути действует только в процессе проверки. Обычная сборка и сравнение --exact не менялись.

```bash
set -euo pipefail
out=$(mktemp -d)
for cc in gcc clang; do
    python3 -S emit_host.py "$out/$cc" --cc "$cc" --members
done
python3 -S - "$out" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys, tempfile
import copy_fields, emit_check, emit_host, install_check, member_patch
import order_check, snapshot_fields, snapshot_patch, verify

root = Path(sys.argv[1])
ref = install_check.read("member-results")["builds"]
base = order_check.program()
sources = [base, snapshot_patch.ordered(base), member_patch.ordered(base),
           snapshot_fields.program(), copy_fields.program(), emit_check.program()]
remap = f"-ffile-prefix-map={verify.HERE.parents[1]}=/workspace/nova"
flags = verify.FLAGS.copy()
for cc in ("gcc", "clang"):
    folder = root / cc
    expected = ref["new-" + cc]["emit"]
    assert expected == ref["old-" + cc]["emit"]
    for mapped in (False, True):
        verify.FLAGS = flags + ([remap] if mapped else [])
        with tempfile.TemporaryDirectory() as work:
            exe = emit_host.native(Path(work), cc, False, (folder / "bootstrap.c").read_text(), True, 13)
            if mapped:
                assert sha256(exe.read_bytes()).hexdigest() == expected
            else:
                assert exe.read_bytes() == (folder / "emit").read_bytes()
            for src in sources:
                assert emit_check.compile_source(exe, src) == emit_check.compile_source(root / "gcc/emit", src)
    print(cc, "ok")
PY
```

Опыт локализует различие при смене пути в этом окружении. Для переноса между машинами с другими версиями инструментов побайтное совпадение не гарантируется. Если различаются определения, исходный C или расширение разбора, одного объяснения через путь недостаточно.
