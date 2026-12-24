# B4. Как часто refs отвечает на файлах самой Nova

> На [следующем этапе](REFS_RECORDS.md) в --paths появился один подтверждённый ответ на этих исходниках. Здесь обе сравниваемые версии предшествуют переносу структур.

24 декабря 2026 года по UTC. [План](REFS_CORPUS_PLAN.md) и [результаты по файлам](diagnostic-results/refs-corpus.csv). Зафиксирован срез Git `3284d96`, перед [добавлением прямого вызова](REFS_CALLS.md). Четыре бинарника те же, что в той серии. Набор не пополнялся новыми текстами, написанными ради опыта.

**Гипотеза не подтвердилась.** На целых файлах `--paths` дал 0 прогнозов из 120 и до, и после подключения вызова. Удачный результат в 48 специально подобранных случаях не даёт оснований ожидать экономии времени на всём репозитории. На каждом отказе клиенту нужен ещё и обычный компилятор.

## Что вошло

Ровно один запрос на каждый обычный отслеживаемый файл с расширением .nova, без склейки, разбиения по функциям, удаления комментариев, запуска программ или исправления ошибочных примеров. Все 120 blob различны, всего 314 669 байт. Утилиты GCC и Clang совпали по коду и байтам у каждой версии. Все причины отказа тоже совпали.

| Проверка | Итог по файлам |
|---|---|
| Обе версии refs с --paths | 112 profile, 6 bind, 2 parse |
| Отдельная проверка каждого файла через Compiler.build(library=True) | 79 успешных, 28 E_TYPE, 11 E_UNKNOWN, 2 E_SYNTAX |
| Число деклараций среди 79 успешных | 15 файлов с одной, 20 с двумя, 44 как минимум с тремя |
| Содержимое этих 79 файлов | 282 функции, 44 файла с объявлениями записей |
| Возвращаемый тип с префиксом & | Только [choose](../examples/v01/choose.nova) с &Item |
| Возвращаемый тип String | Только first в [strings](../examples/v01/strings.nova) |
| Прямое обращение к функции с результатом-ссылкой из тела функции с результатом-ссылкой | 0 файлов, в том числе с двумя функциями |

Статистика типов и вызовов относится только к прошедшим по отдельности библиотекам. Тест на прямые обращения ищет по дереву вызов известных в файле имён с соответствующим результатом и учитывал бы даже самовызов. Происхождение именно возвращаемого значения при этом не требуется. Пустые ячейки последних пяти столбцов при ошибке означают отсутствие анализа. Файлы с ошибками включают части более крупных программ, например [arithmetic](arithmetic.nova) с зависимостями. Число 41 не является счётом поломок компилятора.

Есть ровно один подходящий пример выбора ссылки на объявленную структуру. В нём две декларации, но только одна функция. Это причина отдельно проверить [проход по структурам](RECORD_ROOTS.md). Для оценки вызовов потребуются другие, заранее отобранные по независимому критерию модули. Текущие числа не оценивают долю запросов программирующего агента, стоимость правок или поведение других проектов.

## Воспроизведение

Из compiler/bootstrap подготовить `$out` и четыре варианта refs по [инструкции](REFS_CALLS.md#воспроизведение) на `6826b6f`. Для эталона и генератора использовать те же исходники компилятора. Путь к файлу CSV ниже дан для дерева с опубликованными результатами. При сверке нужен полный клон с объектами `3284d96`. Запись идёт только во временный каталог. Изменение результата требует перехода от profile к подтверждённому прогнозу. Поскольку таких переходов не было, в этой серии проверен только путь отказов. Матрицы успешных прогнозов проверяются отдельно.

```bash
python3 -S - "$out/old-paths-gcc" "$out/old-paths-clang" "$out/new-paths-gcc" "$out/new-paths-clang" > "$out/files.csv" <<'PY'
import csv, json, subprocess as sp, sys
from pathlib import Path
import refs_check as refs
from subset import Compiler, Error, nodes

assert __debug__
git = ["git","-C","../.."]
files = sp.check_output([*git,"ls-tree","-rz","3284d96"]).split(b"\0")
tools = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
assert len(tools) == 4

def predict(tool, data):
    p = sp.run([tool], input=data, capture_output=True, timeout=30)
    assert p.returncode in (0,2) and not p.stderr
    return p.returncode, p.stdout

def explain(c, error, pair):
    status, data = pair
    if status == 2:
        reason = json.loads(data)["unknown"]
        assert reason in ("utf8","size","parse","bind","profile","output","limit")
        assert pair == refs.wire(reason)
        return reason
    if error:
        expected = error.code, error.pos, error.message, tuple(error.related)
    else:
        assert len(c.fns) in (1,2)
        if len(c.fns) == 1:
            name, = c.fns
        else:
            name, = [f for f,(_,_,_,body) in c.fns.items()
                     if any(n.op == "call" and n.args[0].op == "id"
                            and n.args[0].args[0] in c.fns for n in nodes(body))]
        expected = "ok", tuple(c.info[name]["returns_ref_from"])
        if len(c.fns) == 2:
            expected += (name,)
    assert pair == refs.wire(expected), (path, pair, expected)
    return expected[0]

out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow("path blob bytes compiler old new records functions references strings calls".split())
for entry in files:
    if not entry.endswith(b".nova"):
        continue
    meta, path = entry.decode().split("\t",1)
    mode, kind, oid = meta.split()
    if not mode.startswith("100") or kind != "blob":
        continue
    raw = sp.check_output([*git,"cat-file","blob",oid])
    error = c = None
    try:
        c = Compiler(raw.decode())
        c.build(library=True)
    except Error as e:
        error = e
    before, b, after, a = [predict(tool,raw) for tool in tools]
    assert before == b and after == a, path
    if before != after:
        assert before == refs.wire("profile") and after[0] == 0
    tags = [explain(c,error,pair) for pair in (before,after)]
    fields = [""] * 5
    if not error:
        refs_out, strings, calls = [], [], []
        for f, (_,params,result,body) in c.fns.items():
            if result.startswith("&"):
                refs_out.append(f + ":" + result)
                for n in nodes(body):
                    if n.op == "call" and n.args[0].op == "id":
                        g = n.args[0].args[0]
                        if g in c.fns and c.fns[g][2].startswith("&"):
                            calls.append(f + ">" + g)
            if result == "String":
                strings.append(f)
        fields = [len(c.records), len(c.fns), *[" ".join(x) for x in (refs_out,strings,calls)]]
    out.writerow([path,oid,len(raw),error.code if error else "ok",*tags,*fields])
PY
python3 -S - "$out/files.csv" <<'PY'
from collections import Counter
import csv, sys
rows = list(csv.DictReader(open(sys.argv[1])))
for label, cases in (("files",rows),("unique",list({r["blob"]:r for r in rows}.values()))):
    print(label,len(cases),"bytes",sum(int(x["bytes"]) for x in cases))
    for k in ("compiler","old","new"):
        print(k,dict(sorted(Counter(x[k] for x in cases).items())))
    good = [x for x in cases if x["compiler"]=="ok"]
    print("declarations",dict(sorted(Counter(min(3,int(x["functions"])+int(x["records"])) for x in good).items())))
    print("records",sum(bool(int(x["records"])) for x in good))
    print("functions",sum(int(x["functions"]) for x in good))
    for k in ("references","strings","calls"):
        print(k,sum(bool(x[k]) for x in good),sum(len(x[k].split()) for x in good))
    print("two functions with call", sum(bool(x["calls"]) and x["functions"]=="2" for x in good))
    print("returns",dict(sorted(Counter(s.split(":")[1] for x in good for s in x["references"].split()).items())))
    print("changed",sum(x["old"]!=x["new"] for x in cases))
PY
cmp "$out/files.csv" diagnostic-results/refs-corpus.csv
```
