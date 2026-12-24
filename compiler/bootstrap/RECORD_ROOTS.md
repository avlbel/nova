# B4. Источники общей ссылки на структуру

> После этого опыта [проход подключён в --paths](REFS_RECORDS.md). Ниже описана проверка до переноса.

24 декабря 2026 года по UTC. [План и критерии](RECORD_ROOTS_PLAN.md), [разметка](record_roots_cases.py), [проход на Nova](record_roots.nova), [стенд](record_roots_check.py), [результаты](diagnostic-results/record-roots.txt) и [контроли](diagnostic-results/record-controls.txt).

**Один новый ответ на 120 неизменённых файлах.** После разбора и связывания B3 отдельный проход правильно находит оба источника в [choose.nova](../examples/v01/choose.nova). Это единственный явный результат-ссылка среди 282 функций, прошедших полную проверку по файлам в [зафиксированном срезе](REFS_CORPUS.md). Ветви `--paths` и допуск комплекта B4 в этом опыте не менялись.

```nova
struct Item { id: i32 }

fn choose(a: &Item, b: &Item, left: bool) -> &Item {
    if left {
        return a
    }
    return b
}
```

При истинном left выбирается параметр a, при продолжении после if — b. Оба попадают в статическую сводку. Компилятор сохраняет оба пути даже при литеральном условии. Совпадение формы двух разных структур не означает, что ссылку на одну можно вернуть как ссылку на другую.

## Границы и алгоритм

- [Оболочка](origin_probe.c) на C вызывает новый код только с согласованными таблицами одного успешного разбора и связывания. В протоколе 10 и 11 означают остановку до прохода. Позиции параметров и целей — номера токенов. Коды имён из той же индексации нужны для точного сопоставления имён типов.
- Допущена одна функция в любом порядке среди плоских struct. Каждое поле, в том числе в неиспользуемом типе, должно быть i32, bool или usize. Параметры могут быть bool и общими ссылками на тот же объявленный тип структуры, который указан за `&` в результате. Пустая структура допустима.
- На прямом проходе параметры получают собственное происхождение. Простые неизменяемые привязки копируют его с учётом номера объявления. Проверяются условия if из имён bool или литералов, возвраты имён общих ссылок помечают исходные параметры. Обход завершается отказом при любой неподдержанной форме, включая присваивание, обращение к полю, вызов и исключительную ссылку. Вне этого профиля диагностика остаётся полному компилятору.
- В обратном порядке для каждого оператора вычисляется, завершает ли он управление. Для return это всегда так. Для if должны завершиться обе ветви. Проверка блока перескакивает через вложенные операторы по finish и запоминает первого недостижимого соседа. Минимальный индекс среди всех таких кандидатов даёт первую ошибку E_TYPE, даже когда дефектов несколько. Только затем проверяется отсутствие возврата на выходе из функции. При успехе выдаются уникальные номера именно параметров в порядке объявления. Клиент сравнения также проверяет отсортированные имена.
- Время после связывания линейно по объёму таблиц и текста. Каждый оператор — непосредственный ребёнок ровно одного блока. В новом проходе нет рекурсии. Массив Origin из трёх слов и ещё один массив из одного слова на токен, плюс до одного слова на параметр для выдачи. Второй массив после проверки типов хранит признаки завершения. Сверх этого расчёта остаются живы входные таблицы, включая codes. При исчерпании лимита нет частичного ответа. Это оценка размеров массивов без измерения RSS.

## Проверка

| Набор | Всего | Источники | E_TYPE | Без прогноза |
|---|---:|---:|---:|---:|
| Пример, области имён, конкурирующие ошибки | 11 | 7 | 4 | 0 |
| Положение деклараций, имена типов, условия, выходы, вложенность | 4 608 | 2 538 | 2 070 | 0 |
| Вне профиля | 29 | 0 | 0 | 29 |
| Разные тексты после 30 000 генераций с seed 2691 | 29 919 | 5 793 | 4 712 | 19 414 |

Ожидаемые ответы в первых двух группах заданы до реализации. Для каждого выданного прогноза проверяется соответствие Compiler в библиотечном режиме. Для успеха сравниваются и номера параметров, для двух ошибок — код, сообщение, позиция и связанные места. В наборе правок менялись символы, отдельные слова и целые группы имён. Все 10 505 полученных прогнозов совпали. При отказе на произвольной правке требование полноты не предъявляется.

Отдельно 16 проб с глубиной 0, 1, 64 и 4 096. На каждой глубине один точный ответ и три отказа без списка при уменьшении места для таблиц, работы связывания или ответа. На глубине 4 096 эталон задан по построению из-за ограничения рекурсии Python. На остальных трёх глубинах выполнена дополнительная сверка с Compiler.

Проверены 12 сборок. Python с обычной генерацией C и с --opt-ir, а также одинаковый C (187 754 байта) от двух комплектов B4. Для каждого варианта — GCC и Clang в обычном режиме и под ASan/UBSan. Внутри серии сверены ответы, между сериями совпали отпечатки входов и выходов. Набор из 935 тестов компилятора прошёл. В тесте на полных файлах с C от B4 получено 111 отказов по профилю, 2 при разборе, 6 при связывании и один успех с a, b во всех четырёх сборках.

### Чувствительность тестов

Шесть изменений по одному, от исходного текста прохода в памяти. Сравнение полей и номеров с неизменённым проходом, GCC и C от Python. Во всех случаях программы завершились штатно. Числа обозначают изменившиеся ответы внутри соответствующей группы тестов.

| Намеренная ошибка | Примеры | Матрица | Вне профиля |
|---|---:|---:|---:|
| Пропуск сравнения типов параметра и результата | 0 | 0 | 3 |
| Достаточно выхода из одной ветви | 3 | 2 664 | 0 |
| Игнорировать недостижимый код в ветвях | 2 | 0 | 0 |
| Отвергать копии общей ссылки | 2 | 4 608 | 0 |
| Не проверять допустимость типов полей | 0 | 0 | 2 |
| Разрешить функцию только последней | 1 | 4 096 | 0 |

Одна матрица пропустила бы три из шести дефектов. Нужны и примеры с конкурирующими ошибками, и проверки отказов. Это контроль конкретных ошибок, без доказательства полноты тестов.

## Повторение

Из compiler/bootstrap в окружении [Cloud](../../CLOUD.md). Быстрая проверка одной командой `python3 -S record_roots_check.py --smoke`. Для полных серий нужны GCC, Clang, runtime санитайзеров и объекты Git из [проверки целых файлов](REFS_CORPUS.md).

```bash
set -euo pipefail
out=$(mktemp -d)
for cc in gcc clang; do bash build_b4.sh --cc "$cc" "$out/$cc"; done
{
    python3 -S record_roots_check.py
    python3 -S record_roots_check.py --sanitize
    python3 -S record_roots_check.py --kits "$out/gcc" "$out/clang"
    python3 -S record_roots_check.py --kits "$out/gcc" "$out/clang" --sanitize
} > "$out/record-roots.txt"
cmp "$out/record-roots.txt" diagnostic-results/record-roots.txt
```

```bash
python3 -S - "$out/gcc" "$out/clang" > "$out/controls.txt" <<'PY'
from collections import Counter
import csv, subprocess as sp, sys, tempfile
from pathlib import Path
import record_roots_check as s

rows = list(csv.DictReader(open("diagnostic-results/refs-corpus.csv")))
texts = [sp.check_output(["git","cat-file","blob",r["blob"]]).decode() for r in rows]
kit = [Path(t).resolve(strict=True) for t in sys.argv[1:]]
assert len(rows) == 120 and len(kit) == 2 and __debug__
probe = "record_roots_probe.c"
code = s.flow_kit.emit(kit, s.program().encode())
answers = []
for san in (False,True):
    with tempfile.TemporaryDirectory() as work:
        runners = s.flow_kit.build(Path(work), code, probe, san)
        _, raw = s.flow.execute(runners, [s.sub.request(x) for x in texts])
        parsed = list(s.flow.decode(raw))
        answers.append(parsed)
        counts = Counter()
        for row, text, result in zip(rows,texts,parsed,strict=True):
            counts[result[0][0]] += 1
            reply = s.decode(text,result)
            if reply:
                assert reply == s.sub.oracle(text,result[1])
                print(san,row["path"],reply)
        print(san,dict(sorted(counts.items())))
assert answers[0] == answers[1]

changes = [
    ("if codes[f.begin + 1] != codes[h.result + 1] { return bad }", ""),
    ("yes.closes && no.closes","yes.closes || no.closes"),
    ("if body.dead < first { return body }","if body.dead <= stmts.len { return body }"),
    ("src.kind == 0","src.kind != 3"),
    ('if ref_atom(text, t) == 0 && !spells(text, t, "usize") { return heads.len }', ""),
    ("if selected == heads.len { return heads.len }",
     "if selected == heads.len || selected + 1 != heads.len { return heads.len }"),
]
groups = [[s.sub.request(t) for t,_ in fn()] for fn in (s.cases.directed,s.cases.matrix)]
groups.append([s.sub.request(t) for t in s.cases.excluded()])
assert [len(g) for g in groups] == [11,4608,29]
def trial(source):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root/"lexer.c").write_text(s.names_check.v.check(s.flow.program() + source))
        tool = root/"test"
        sp.run(["gcc",*s.names_check.v.FLAGS,"-I",root,s.flow.HERE/probe,"-o",tool],check=True)
        for group in groups:
            _,raw = s.flow.execute({"gcc":tool},group)
            result = list(s.flow.decode(raw))
            assert len(result)==len(group)
            yield result

original = Path("record_roots.nova").read_text()
control = list(trial(original))
for i,(old,new) in enumerate(changes,1):
    assert original.count(old) == 1
    test = trial(original.replace(old,new))
    diff = [sum(a!=b for a,b in zip(x,y,strict=True)) for x,y in zip(control,test,strict=True)]
    print(i,*diff,flush=True)
    assert sum(diff)>0
PY
cmp "$out/controls.txt" diagnostic-results/record-controls.txt
```

## Перед подключением

В [диспетчере](path_driver.c) сейчас две декларации ведут к подстановке. Одна структура и одна функция требуют другой ветви. Различать их по составу заголовков. Сохранить коды имён до конца работы с типами и однозначно определить формат ответа по числу функций. Снова сопоставить все прежние ответы, отказы, размеры, время процесса с повтором после отказа и результаты на неизменённых файлах. Польза для произвольных агентских запросов и скорость нативных программ пока не измерены.
