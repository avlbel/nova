# B4. Проверка происхождения ссылки через один вызов

24 декабря 2026 года по UTC. После [#265](https://github.com/avlbel/nova/pull/265) `1f74cb3`. [План](CALL_ROOTS_PLAN.md) `6aa6dcb`, [48 модулей с разметкой](call-roots.jsonl) `b1064ea`, [ответы процессов](diagnostic-results/call-roots.jsonl). Разметка зафиксирована до получения ответов. Штатный компилятор уже учитывает вызовы. Цель следующего переноса — отдельная утилита [refs с --paths](REFS_UNIT.md).

**Сводка вызываемой функции g даёт нужные имена, но для ответа в f предварительно придётся проверить типы всех аргументов.** Утилита правильно спрогнозировала g во всех 48 предъявлениях. На каждом двухфункциональном модуле получен статус 2 с причиной profile. У штатного компилятора 24 успеха, 16 E_ESCAPE и 8 E_TYPE. Все они совпали с предварительной разметкой, включая позиции и связанные места. Варианты g повторяются, это не 48 разных вызываемых функций.

## Пример

```nova
fn g(z:&i32,a:&i32,k:bool)->&i32{return z}
fn f(p:&i32,q:&i32,k:bool,wrong:&bool)->&i32{
let v=1
let r=&v
let s=r
return g(q,p,k)
}
```

Для g источник z. Он стоит первым в сигнатуре. В вызове ему соответствует q, что даёт итог для f. При `g(p,s,k)` локальный корень s не попадает в результат. При `g(p,wrong,k)` происхождение z по-прежнему известно, но нарушен тип второго аргумента. Правильным ответом будет E_TYPE.

В контрольных программах g возвращает один из двух параметров или оба возможны через if. Подставляем соответствующие фактические аргументы, раскрываем цепочку s → r → локальная переменная v, объединяем корни и удаляем повторы. Локальный корень в результате вызывает E_ESCAPE на return у f. Если вызов записан в промежуточную привязку, ошибка указывает на последующий возврат. Порядок объявления функций меняется вместе с формой возврата. Независимый вклад этих двух факторов на таком наборе не оценивается.

## Отрицательные проверки

После основной сверки применены упрощённые правила к тем же данным. Числа не складываются.

| Изменение правила | Несовпадений |
|---|---:|
| Подстановка до проверки типов, ошибка не рассматривается | 8 из 48 |
| Сопоставление аргументов по алфавиту имён z и a | 24 из 40 типизированных |
| Объединение всех фактических ссылок, включая отброшенные | 16 из 40 |
| Отсечение ветви g по литералу условия в f | 4 из 16 с двумя возможными источниками |

В восьми отрицательных проверках типа параметр с именем wrong специально выбран неверного типа. Такой признак используется только для подсчёта результатов по заранее размеченной группе. Будущей реализации нужны типы выражений, сигнатура и порядок вычисления аргументов. Во всех остальных случаях порядок позиций задан сигнатурой, множество возвращаемых имён в JSON отсортировано. В частности, два фактических аргумента могут сводиться к одному номеру. Вызов с литералом true или false не сужает сводку полной проверки.

## Повторение

Из compiler/bootstrap в [окружении проекта](../../CLOUD.md). В каждой строке ответа номер с единицы, статус и полный значимый поток штатной команды, затем две пары из статуса и stdout утилиты на g и модуле. На успехе Python используется stdout, на ошибке stderr. Другой поток проверен на пустоту. Применён запуск из [стенда измерений](refs_time.py) без использования его длительностей. Оба бинарных файла обязаны дать одинаковые ответы.

```bash
set -euo pipefail
out=$(mktemp -d)
for cc in gcc clang; do
    bash build_b4.sh --cc "$cc" "$out/$cc"
    bash build_refs.sh --paths --cc "$cc" "$out/$cc" "$out/refs-$cc"
done
python3 -S - "$out/refs-gcc" "$out/refs-clang" > "$out/observed" <<'PY'
from collections import Counter
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import refs_time as base

tools = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
assert len(tools) == 2 and __debug__
rows = Path("call-roots.jsonl").read_text().splitlines()
assert len(rows) == 48
counts = Counter()
with tempfile.TemporaryDirectory() as work:
    for number, line in enumerate(rows, 1):
        row = json.loads(line)
        g = row["g"]
        text = "\n".join([g, row["f"]] if row["first"] == "g" else [row["f"], g])
        expected = row["expected"]
        root = Path(work)
        (root / "q.nova").write_text(text)
        _, code, raw = base.invoke(root, None)
        got = json.loads(base.compact(raw, code))["prediction"]
        observed = []
        for source in (g, text):
            results = []
            for exe in tools:
                p = sp.run([exe], input=source.encode(), capture_output=True, timeout=15)
                assert not p.stderr and p.returncode in (0, 2)
                results.append([p.returncode, p.stdout.decode()])
            assert results[0] == results[1]
            observed.append(results[0])
        print(json.dumps([number, code, raw, *observed], separators=(",", ":")))
        counts[got.get("code", "ok"), got == expected] += 1
        counts["g", observed[0][0], json.loads(observed[0][1]) == {"prediction": {"returns_ref_from": row["parameters"]}}] += 1
        counts["module", observed[1][0], observed[1][1].strip()] += 1
print(counts, file=sys.stderr)
PY
cmp "$out/observed" diagnostic-results/call-roots.jsonl
```

Для пересчёта контрольных правил непосредственно на сохранённых данных

```bash
python3 -S - diagnostic-results/call-roots.jsonl <<'PY'
import json,sys
from collections import Counter
cases=[json.loads(line) for line in open("call-roots.jsonl")]
obs=[json.loads(line) for line in open(sys.argv[1])]
counts=Counter()
for i,(row,(number,status,raw,sub,whole)) in enumerate(zip(cases,obs,strict=True),1):
    assert i==number
    ref=json.loads(raw)
    if status==0:
        expected={"returns_ref_from":ref["f"]["returns_ref_from"]}
        assert ref["g"]["returns_ref_from"]==row["parameters"]
    else:
        expected={k:ref[k] for k in ("code","pos","message","related")}
    assert expected==row["expected"]
    assert sub[0]==0 and json.loads(sub[1])["prediction"]["returns_ref_from"]==row["parameters"]
    assert whole==[2,'{"unknown":"profile"}\n']
    args=row["actual"]
    params=row["parameters"]
    def subst(order):
        roots=sorted({args[order.index(p)] for p in params})
        return "E_ESCAPE" if "s" in roots else roots
    decision=expected.get("code",expected.get("returns_ref_from"))
    counts['all']+=1
    counts['with_type_first']+=decision==("E_TYPE" if "wrong" in args else subst("za"))
    counts['without_type_check']+=decision!=subst("za")
    if "wrong" not in args:
        counts['swapped']+=decision!=subst("az")
        counts['all_sources']+=decision!=("E_ESCAPE" if "s" in args else sorted(set(args)))
        if len(params)==2:
            one=args[0 if ",true)" in row["f"] else 1]
            counts['narrowed']+=decision!=("E_ESCAPE" if one=="s" else [one])
print(counts)
PY
```

Ожидается `all=48`, `with_type_first=48` и четыре числа несовпадений из таблицы.

## Дальнейшая проверка

[Этот опыт выполнен на Nova](SUBSTITUTE.md). Ниже первоначальная постановка.

Проверить отдельный проход на Nova на таблицах B3, начиная с двух функций и одного прямого вызова, общей ссылки на i32 или bool, без записей и рекурсии. Сначала связать вызов с сигнатурой и проверить все аргументы по порядку, затем переносить номера источников в вызывающую функцию. До подключения повторить эти тексты, добавить неизвестную цель, неверную арность, два ошибочных аргумента, два вызова, неполное тело, ограничения памяти и совпадение имён в разных функциях. Наблюдения не дают разрешения на выпуск и не оценивают производительность.
