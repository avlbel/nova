# B4. Контроли для переноса ссылок через вызов

24 декабря 2026 года по UTC. После [проверки на таблицах](SUBSTITUTE.md) `c4945ee`.

## Намеренные ошибки

[План](SUBSTITUTE_PLAN.md#чувствительность-испытаний) `901afbc`. По одному изменению в памяти. Число отличий от контрольной выдачи по всем полям внутреннего ответа, включая номера токенов. GCC, обычная генерация C через Python. Все сборки и запуски завершились штатно.

| Изменение | 48 модулей | Матрица | Ширина | Вне профиля |
|---|---:|---:|---:|---:|
| Проверять тип только у выбранных аргументов | 8 | 1 816 | 0 | 0 |
| Сообщать последнюю ошибку типа | 0 | 864 | 0 | 0 |
| Выбрать все ссылки | 16 | 576 | 71 | 0 |
| Оставить первый возврат двух ветвей | 8 | 192 | 0 | 0 |
| Указать привязку вместо return при E_ESCAPE | 8 | 336 | 0 | 0 |
| Поменять первые две ссылки местами, если они стоят в начале | 24 | 288 | 6 | 0 |
| Игнорировать цель вызова | 0 | 0 | 0 | 2 |
| Игнорировать имя после return промежуточного результата | 0 | 0 | 0 | 1 |

Исходные 48 примеров не различали три нарушения. Матрица даёт два неверных типа в одном вызове, а исключения ловят ошибочные допуски. Для повтора в compiler/bootstrap

```bash
python3 -S - <<'PY'
from pathlib import Path
import subprocess as sp
import tempfile
import substitute_check as s

changes = [
    ("got != want && answer.kind == 1", "got != want && answer.kind == 1 && roots[name].at != 0"),
    ("got != want && answer.kind == 1", "got != want"),
    ("roots[fields[i].name].at != 0", "roots[fields[i].name].kind == 1"),
    ("roots[name].at = ret.at", "if i <= begin + 1 { roots[name].at = ret.at }"),
    ("ref_decision(5, ret.at", "ref_decision(5, call.at"),
    ("let arg = nodes[first + 1 + (i - callee.first)]",
     """var pos = i - callee.first
            if pos < 2 && callee.after - callee.first >= 2 && roots[fields[callee.first].name].kind == 1 && roots[fields[callee.first + 1].name].kind == 1 {
                pos = 1 - pos
            }
            let arg = nodes[first + 1 + pos]"""),
    (" || targets[head.at] != callee.name + 1", ""),
    (" || targets[value.at] != alias + 1", ""),
]
groups = [[s.request(t) for t, _ in fn()] for fn in (s.cases.frozen, s.cases.matrix, s.cases.widths)]
groups.append([s.request(t) for t in s.cases.excluded()])
assert [len(g) for g in groups] == [48, 4608, 72, 26]
source = (s.flow.HERE / "substitute.nova").read_text()
assert s.program().endswith(source)

def results(code):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "lexer.c").write_text(s.names_check.v.check(s.flow.program() + code))
        tool = root / "probe"
        sp.run(["gcc", *s.names_check.v.FLAGS, "-I", root, s.flow.HERE / "substitute_probe.c",
                "-o", tool], check=True)
        for group in groups:
            _, raw = s.flow.execute({"gcc": tool}, group)
            rows = list(s.flow.decode(raw))
            assert len(rows) == len(group)
            yield rows

ref = list(results(source))
for i, (needle, replacement) in enumerate(changes, 1):
    assert source.count(needle) == 1
    test = results(source.replace(needle, replacement))
    diffs = [sum(a != b for a,b in zip(x,y,strict=True)) for x,y in zip(ref,test,strict=True)]
    print(i, *diffs, flush=True)
    assert sum(diffs) > 0
PY
```

## Цена имени

[План](SUBSTITUTE_PLAN.md#цена-имени-в-ответе) `8a86c47`. Сравнение формы сообщения на сохранённых ответах и успешных программах из матрицы. В матрице источник у обеих функций может называться a или z. В 528 из 1 056 успешных строк списки источников у двух функций различаются. Одиночный список имеет смысл, если получатель и отправитель заранее согласовали, для какой функции он предназначен.

Пример четырёх вариантов для вызова `source(a,true,a)` из [отчёта](SUBSTITUTE.md#что-вычисляется), сначала без явного имени, затем с полем function, затем с объектом functions для одной и для обеих функций

```jsonl
{"prediction":{"returns_ref_from":["a"]}}
{"prediction":{"function":"use","returns_ref_from":["a"]}}
{"prediction":{"functions":{"use":{"returns_ref_from":["a"]}}}}
{"prediction":{"functions":{"source":{"returns_ref_from":["a","z"]},"use":{"returns_ref_from":["a"]}}}}
```

Суммы по одному ответу на текст. В каждой ячейке байты UTF-8 и число токенов. Здесь числа токенов совпали для обоих словарей. Каждый ответ заканчивается переводом строки и кодируется отдельно. Длинное имя — повтор первых 24 успешных программ с заменой f на `read_fallback_reference_from_local_or_remote_cache`, с повторной проверкой Compiler.

| Форма | 24 успеха с f | 1 056 успехов с use | 24 успеха с длинным именем |
|---|---:|---:|---:|
| Без имени | 1 024 / 248 | 44 736 / 10 752 | 1 024 / 248 |
| function | 1 384 / 344 | 62 688 / 14 976 | 2 560 / 536 |
| functions с одним именем | 1 504 / 368 | 67 968 / 16 032 | 2 680 / 560 |
| functions с обоими именами | 2 280 / 600 | 106 752 / 25 920 | 3 456 / 792 |

При коротких именах максимальная добавка на ответ в обоих словарях для function составила 4 токена, для одного имени в functions — 5, для двух — 16. Порог 6 выдержали две формы. При длинном имени добавки составили 12, 13 и 24. Поле function — кандидат для следующего опыта с одним ответом для вызывающей функции. Группировка по двум именам даёт больше сведений и может быть выгодна агенту, который иначе запросил бы их по очереди. Эту задачу здесь не измеряли.

### Отказ и повтор

По всем 48 исходным модулям, включая 24 ошибки. Сохранены [фактические ответы](diagnostic-results/call-roots.jsonl). Успешная фильтрация оставляет имя вызывающей функции и список её источников. На ошибке остаются код, сообщение, позиция и связанные места. В первой строке использован полный поток inspect с форматированием. В остальных строках компактный JSON. Первая строка содержит больше сведений.

| Сообщения, доступные агенту | Байты | o200k_base | cl100k_base |
|---|---:|---:|---:|
| Нынешний отказ и полный ответ Python | 14 526 | 4 604 | 4 532 |
| Отказ и отфильтрованный ответ Python | 4 870 | 1 192 | 1 216 |
| Только отфильтрованный ответ | 3 814 | 952 | 976 |

Между двумя последними строками ровно 5 токенов отказа на запрос. Клиент может сам скрыть от агента отказ при обязательном повторе и отфильтровать вывод. Тогда объём будет таким же, как при прямой выдаче. Для отдельной команды остаётся проверить пользу устранения повторных запусков. Здесь прямая выдача смоделирована. Не измерялись входные команды, текст задачи, расходы на исправления, время и стоимость успешной правки.

Повторить с [обоими словарями](REFS_COST.md), tiktoken 0.14.0, encode_ordinary. Последние два числа в строках успешных групп — максимальные добавки относительно ответа без имени. Для группы all сравнения с ответом без имени нет, эти столбцы нулевые.

```bash
python3 - <<'PY'
from collections import defaultdict
import json
from pathlib import Path
import tiktoken
from substitute_check import Compiler, cases

enc = [tiktoken.get_encoding(k) for k in ("o200k_base", "cl100k_base")]
print(tiktoken.__version__)
totals = defaultdict(list)

def cost(*messages):
    return [sum(len(x.encode()) for x in messages)] + [
        sum(len(codec.encode_ordinary(x)) for x in messages) for codec in enc]

def predict(obj):
    return json.dumps({"prediction": obj}, separators=(",", ":")) + "\n"

def projections(group, name, other, obj):
    x = {"returns_ref_from": obj[name]["returns_ref_from"]}
    y = {"returns_ref_from": obj[other]["returns_ref_from"]}
    field = predict({"function": name, **x})
    for key, message in {
        "bare": predict(x), "field": field, "one": predict({"functions": {name: x}}),
        "both": predict({"functions": dict(sorted([(name, x), (other, y)]))}),
    }.items():
        totals[group, key].append(cost(message))
    return field

raw = Path("diagnostic-results/call-roots.jsonl").read_text().splitlines()
long = "read_fallback_reference_from_local_or_remote_cache"
for index, (line, (text, expected)) in enumerate(zip(raw, cases.frozen(), strict=True), 1):
    i, rc, msg, _, (status, refusal) = json.loads(line)
    assert i == index and status == 2 and json.loads(refusal) == {"unknown": "profile"}
    d = json.loads(msg)
    if rc == 0:
        assert expected == ("ok", tuple(d["f"]["returns_ref_from"]))
        named = projections("frozen", "f", "g", d)
        comp = Compiler(text.replace("fn f(", "fn " + long + "("))
        comp.build(library=True)
        assert comp.info[long] == d["f"]
        projections("long", long, "g", comp.info)
    else:
        assert rc == 1 and d["code"] == expected[0]
        named = predict({k:d[k] for k in ("code","message","pos","related")})
    for key, msgs in (("current",(refusal,msg)), ("filtered",(refusal,named)), ("direct",(named,))):
        totals["all", key].append(cost(*msgs))

different = 0
for text, expected in cases.matrix():
    if expected[0] != "ok":
        continue
    comp = Compiler(text)
    comp.build(library=True)
    names = {k:set(v["returns_ref_from"]) for k,v in comp.info.items()}
    assert names["use"] == set(expected[1]) and all(v <= {"a","z"} for v in names.values())
    different += names["use"] != names["source"]
    projections("matrix", "use", "source", comp.info)
print("different", different)
for (group,key), rows in totals.items():
    baseline = totals[group, "bare"] if group != "all" else rows
    extra = [max(a[i]-b[i] for a,b in zip(rows,baseline,strict=True)) for i in (1,2)]
    print(group, key, len(rows), *map(sum,zip(*rows)), *extra)
PY
```
