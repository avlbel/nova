# B4. Полная цена одной копии из результата вызова или литерала

27 декабря 2026 года по UTC. После [#313](https://github.com/avlbel/nova/pull/313) на `19b905b`. [План](DIRECT_COST_PLAN.md) `bfd54f8`, [измеритель](indexed_time.py) и [пересчёт](indexed_audit.py) `0b05c81`. Проба на `f514703`, полный запуск на `a912ce1`, данные `b4a3415`.

**Приёмка пройдена.** Для [direct_host.py](DIRECT_COPIES.md) относительно [установленного --extended-fields](RECORD_INSTALL.md) нет превышений ни у кандидата, ни у повторов. Можно проверить отдельную установку. Цена относительно Python остаётся существенной по памяти. Результат проверки файла ничего не говорит о времени исполнения клиентского кода.

## Границы и наблюдения

Linux x86-64, AMD EPYC 9V74, CPython 3.12.14, GCC 14.2 и Clang 19.1, привязка к CPU 0 и PYTHONHASHSEED=0. Время от fork до wait4 и пиковый RSS дочернего процесса. Прежний кандидат стал контролем. Все файлы контроля и Python совпали с [record-cost](record-cost/host.json). Из 57 файлов в каждой новой установке отличаются только parser.c и бинарное расширение разбора. C у кандидата 203 243 байта против 201 797. Описание сборок, входов, ожидаемых ответов и окружения в [манифесте](direct-cost/host.json).

Сохранены 115 текстов и все прежние ответы, включая два ожидаемых E_B4. Включены 31 новый текст и все 25 модулей из проверки прямых копий. bind_check, order_check и program_check уже были в исходной группе. Дубли распознаны по байтам. Отдельная группа generator использует те же точки emit, что и base. Пять установок и два повтора обоих контролей в тех же каталогах дают семь меток. После 730 прогревов в каждой серии [проба](direct-pilot/run.csv) содержит 2044 запуска, [полная серия](direct-cost/run.csv) 146 × 7 × 56 × 2 = 114 464 запуска. Проба вне зачёта, [115 выходов за порог](direct-pilot/report.txt) на одиночных наблюдениях. Манифесты различаются только числом раундов и ревизией.

Для каждого текста и каждого порядка по отдельности взята медиана 56 парных отношений к своему контролю, для группы медиана результатов текстов без весов. Пороги до округления 1,10 и 1,05, включая одиночные группы. Повтор контроля проверяется тем же способом. Два расчёта [полного отчёта](direct-cost/report.txt) совпали. Корпус, границы групп и баланс позиций закреплены [тестом](../test_bootstrap_direct_cost01.py).

| Отношение к --extended-fields | Худший текст | Отношение | Худшая группа | Отношение |
|---|---|---:|---|---:|
| Время кандидата | nestedLet16, ab GCC | 1,02930 | self, ba GCC | 1,01634 |
| Время повтора | recordForm2_16, ba Clang | 1,02134 | methodModule, ba GCC | 1,01466 |
| RSS кандидата | nestedResult512, ab Clang | 1,00028 | localModule, ab Clang | 1,00022 |
| RSS повтора | memberModule, ab Clang | 1,00022 | modules, ab Clang | 1,00011 |

На refs_paths, где найдены все 993 поля, время относительно контроля 0,99340–1,00648, к Python 0,89659–0,90778. На генераторе соответственно 0,99269–1,00813 и 0,88272–0,89837. Отношение RSS к контролю 1,00000 для обоих текстов во всех четырёх случаях, к Python около 1,165 и 1,164. По близким к единице отношениям скорости между двумя установками нельзя утверждать об ускорении.

## Повтор из compiler/bootstrap

```bash
set -euo pipefail
python3 -S indexed_time.py --direct --pilot --match direct-pilot | cmp - direct-pilot/report.txt
python3 -S indexed_audit.py --direct --pilot direct-pilot | cmp - direct-pilot/report.txt
python3 -S indexed_time.py --direct --match direct-cost | cmp - direct-cost/report.txt
python3 -S indexed_audit.py --direct direct-cost | cmp - direct-cost/report.txt
python3 -S - <<'PY'
import json
from pathlib import Path
a, b = [json.loads((Path(n) / "host.json").read_text()) for n in ("direct-pilot", "direct-cost")]
assert {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)} == {"revision", "rounds"}
assert a["rounds"] == 1 and b["rounds"] == 56
PY
```

Пересчитаны и совпали с архивом также indexed-results, let-results, result-cost и record-cost. Для нового сбора нужно то же [окружение](RECORD_COST.md), включая исходный путь для точных хешей сборки. На свободной машине, с новым каталогом, сначала выполнить с --pilot и сверить результат, затем отдельно без --pilot.

```bash
set -euo pipefail
out=$(mktemp -d)
collect_direct() {
    local dir=$1
    shift
    env -u PYTHONPATH -u PYTHONDONTWRITEBYTECODE PYTHONHASHSEED=0 taskset -c 0 python3 -S indexed_time.py --direct "$@" --new "$dir" > "$dir.log"
    python3 -S indexed_time.py --direct "$@" --match "$dir" > "$dir/report.txt"
    python3 -S indexed_audit.py --direct "$@" "$dir" | cmp - "$dir/report.txt"
    sed -n '/^counts /,$p' "$dir.log" | cmp - "$dir/report.txt"
}
collect_direct "$out/pilot" --pilot
collect_direct "$out/full"
```
