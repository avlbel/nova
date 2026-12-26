# B4. Где ещё нужен поиск поля в Python

26 декабря 2026 года по UTC. [Основной опыт](RECORD_FIELDS.md) на генераторе дал 942 правильные цели из 942. [Дополнительный план](RECORD_FIELDS_PLAN.md) зафиксирован в `bf5b8cc` после основного опыта. Исполняемый код тот же, что в `36d7047`. Проверены исходники из шести функций program() без правок под результат. Выборки пересекаются.

**Полный охват сохранился лишь на одном из шести модулей.** Все шесть успешно прошли проверку. В местах без цели сработал обычный поиск Python по типу и имени. Это ограничивает самостоятельность прохода на Nova. Ошибок выбора поля в этих примерах не обнаружено.

| Модуль | Вызовы поиска | Разные места | method_host | record_host | Осталось Python |
|---|---:|---:|---:|---:|---:|
| local_check | 1193 | 751 | 691 | 751 | 0 |
| flow_check | 634 | 414 | 405 | 405 | 9 |
| path_check | 913 | 591 | 562 | 562 | 29 |
| unit_check | 1086 | 706 | 677 | 677 | 29 |
| loan_check | 865 | 565 | 534 | 534 | 31 |
| refs_paths | 1525 | 993 | 953 | 953 | 40 |

В [журнале](diagnostic-results/record-modules.txt) даны длины и SHA-256 исходных текстов. Ответ Python для каждого текста включает результат build(True) и сводку info. Хеш этого ответа совпал с ответами обеих установок под GCC и Clang. Сверены последовательности обращений, типы и принадлежность каждой ненулевой цели нужной структуре. Место определяется токеном имени поля. Повторные запросы на одном токене проверены на совпадение.

После подсчёта для каждого пропуска дополнительно прослежено одно объявление до его инициализатора. В пяти модулях остались обращения к копиям `let bad = ref_decision(...)` через `var pending = bad` или `var check = bad`, как в [flow.nova](flow.nova). В refs_paths таких мест 38, ещё два относятся к записям в `value.hit` и `value.name` после копии `let empty = SpanMin {...}` в [span.nova](span.nova). Числа по модулям складывать нельзя. В частности, код обработки потоков входит в несколько программ.

## Сокращённая проверка

```nova
struct A{n:i32}
struct B{n:bool}
fn make()->A{return A{n:4}}
fn f(p:&Array<A>)->i32{
 let x=make()
 var y=x
 return y.n
}
```

[15 вариантов](diagnostic-results/record-copies.txt) проверены после локализации пропусков. При прямом чтении x.n из результата make(), литерала A или p[0] правильная цель равна 4. После одной копии в y при чтении и записи в y.n для первых двух источников цель 0, для третьего 4. Нулевая цель означает обращение к таблице Python. Замена y значением B отвергнута с E_TYPE, запись в неизменяемую копию с E_MUT во всех трёх группах. Совпали полные ответы с Python, включая координаты и сообщения, и журналы GCC и Clang между собой. Сравнение здесь заканчивается на этапе компиляции.

Возможный следующий опыт после приёмки стоимости текущего профиля — разрешить одну копию из let с подтверждённым результатом вызова по значению или литералом структуры. До расширения проверить, что нет продолжения через вторую копию, подмены значения при переприсваивании и обхода правил для ссылок, сущностей, затенения имени, порядка ошибок и прав записи. Этот опыт не меняет правила [record_locals](record_fields.nova) и план измерений.

## Воспроизведение из compiler/bootstrap

Требуется то же [окружение](MEMBER_INSTALL.md), что и для основного опыта. Первая команда включает уточнение формы источника для пропущенных целей. Вторая проверяет сокращённые примеры. Сохранённые данные не перезаписываются.

```bash
set -euo pipefail
python3 -S - <<'PY' | cmp - diagnostic-results/record-modules.txt
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import member_coverage as m
import record_cli
import result_sites
import local_check, flow_check, path_check, unit_check, loan_check, refs_paths

study = record_cli.study
samples = [(mod.__name__, mod.program()) for mod in (
    local_check, flow_check, path_check, unit_check, loan_check, refs_paths)]
data = "".join(json.dumps(s) + "\n" for _, s in samples).encode()
baseline = m.execute(m.HERE.parent, data)
with tempfile.TemporaryDirectory() as work:
    runs = []
    for profile in (study.control, study.candidate):
        pair = []
        for cc in ("gcc", "clang"):
            folder = Path(work) / (profile.__name__ + cc)
            profile.build(folder, cc)
            pair.append(m.execute(folder, data, "origins"))
        assert pair[0] == pair[1]
        runs.append(pair[0])

for (name, text), (ref, _), (old, prior), (new, calls) in zip(samples, baseline, *runs, strict=True):
    print(name, len(text.encode()), sha256(text.encode()).hexdigest(), flush=True)
    assert old == new == ref, (old, new, ref)
    if ref[0] != "ok":
        print("rejected", ref)
        continue
    tree = study.fields.Reference(text)
    counts, added, before = result_sites.observed(tree, calls)
    assert prior == [[*event[:-1], before[event[0]]] for event in calls]
    print("sites", dict(sorted(counts.items())), flush=True)
    seen, missed = {}, Counter()
    kinds, values = m.initializers(tree)
    for event in calls:
        at, owner, _, _, form, use, target = event
        if at in seen:
            assert seen[at] == event
            continue
        seen[at] = event
        if not target:
            if form == "id":
                decl = before[use] - 1
                form = kinds.get(decl, tree.roles[decl])
                assert form == "var/id"
                other = before[tree.indices[values[decl].pos]] - 1
                form += " " + tree.items[decl][0] + " <- " + tree.items[other][0] + " " + kinds.get(other, tree.roles[other])
            missed[owner, form] += 1
    assert len(seen) == counts["new"] + sum(missed.values())
    for key, n in sorted(missed.items()):
        print("lookup", *key, n)
PY
python3 -S - <<'PY' | cmp - diagnostic-results/record-copies.txt
from pathlib import Path
import tempfile, json
import record_cli, member_coverage as m
study = record_cli.study
common = """struct A{n:i32}
struct B{n:bool}
fn make()->A{return A{n:4}}
fn f(p:&Array<A>)->i32{
"""
sources = []
for expr in ("make()", "A{n:4}", "p[0]"):
    for body in ("return x.n", "var y=x\nreturn y.n", "var y=x\ny.n=5\nreturn x.n",
                 "var y=x\ny=B{n:true}\nreturn y.n", "let y=x\ny.n=5\nreturn x.n"):
        sources.append(common + "let x=" + expr + "\n" + body + "\n}")
data = "".join(json.dumps(s) + "\n" for s in sources).encode()
baseline = m.execute(m.HERE.parent, data)
with tempfile.TemporaryDirectory() as work:
    for cc in ("gcc", "clang"):
        folder = Path(work) / cc
        study.candidate.build(folder, cc)
        events = m.execute(folder, data, "origins")
        if cc == "gcc":
            control = events
        assert control == events
    for i, ((ref, _), (reply, calls)) in enumerate(zip(baseline, events, strict=True)):
        assert ref == reply
        print(i, reply[0], [(e[1], e[2], e[-1]) for e in calls])
PY
```

## Сверка на уровне CLI

По дополнительному [плану](RECORD_FIELDS_PLAN.md) `9d2154d` в чистом клоне `36d7047` для каждого из шести модулей проверены --emit-c и --inspect --compact-json, каждый с --opt-ir и без него. Пять установок — исходный Python, method_host.py и record_host.py с GCC и Clang. Для четырёх нативных модулей разбора включены ASan/UBSan. Эти шесть библиотек не исполнялись.

Все 120 команд завершились успешно. В каждом из 24 сравнений байты выдачи, диагностика и статус совпали с Python при тех же флагах, включая пять модулей с неполной таблицей целей. Между разными режимами оптимизации равенство не требуется. Например, на refs_paths прямой выпуск дал 486 497 байт C, через IR получено 482 805. В [протоколе](diagnostic-results/record-module-cli.txt) сохранены размеры и SHA-256.

```bash
set -euo pipefail
python3 -S - <<'PY' | cmp - diagnostic-results/record-module-cli.txt
from hashlib import sha256
from pathlib import Path
import tempfile
import snapshot_cli as cli
import record_cli
import local_check, flow_check, path_check, unit_check, loan_check, refs_paths

with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    envs = record_cli.study.install(root, cli.KEYS, sanitize=True)
    for mod in (local_check, flow_check, path_check, unit_check, loan_check, refs_paths):
        text = mod.program()
        for key in envs:
            (root / key / "sample.nova").write_text(text)
        for option in (("--emit-c",), ("--inspect", "--compact-json")):
            for suffix in ((), ("--opt-ir",)):
                flags = option + suffix
                replies = {k: cli.execute(root / k, flags, env) for k, env in envs.items()}
                reply = replies["python"]
                assert all(row == reply for row in replies.values()), (mod.__name__, flags)
                print(mod.__name__, *flags, reply[0], len(reply[2]), sha256(reply[2]).hexdigest(), flush=True)
PY
```
