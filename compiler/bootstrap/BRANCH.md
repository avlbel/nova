# B4. Где заканчивается ветвь с return

24 декабря 2026 года по UTC. Проверено на `7260a85` после [#250](https://github.com/avlbel/nova/pull/250). [Гипотезы](BRANCH_PLAN.md) `f9986c3`, [контрольные примеры](branch-cases.jsonl) `5d8994d` и `61ed860`. Условия и ответы составлены вручную. Вторая группа из четырёх вариантов с литералом в условии исключает влияние неподдержанного параметра flag по значению. Входы и ожидаемые позиции в ней записаны до сопоставления этих вариантов.

**Обход обеих ветвей важен даже для константного условия.** По исходнику с возвратами z и a отчёт содержит `["a", "z"]` при flag, true и false. Если обе ветви указывают на a, в отчёте только одно имя. В теле `if true{return a}` без продолжения компилятор сообщает `missing return` на fn. В `if false{return &x}else{return &flag}` при локальном целом x первая ошибка — выход локальной ссылки в первой ветви. Замена анализа статического возврата вычислением условия нарушила бы все эти случаи с константами.

## Два вида информации о выходе

```nova
fn f(z:&i32,a:&i32,flag:bool)->&i32{
let v=Array<i32>()
if flag{let b=v
return z}else{let c=v}
let t=v
return a
}
```

В обеих ветвях перемещён v. На 5:7 получен E_MOVE, в связанном месте указан только 4:21. Из первой ветви управление до этой строки не доходит. Если убрать `return z`, достижимы оба перемещения. Если добавить `return a` в конец второй ветви, само продолжение недостижимо. При переносе в Nova нужны отдельные ответы на вопросы о статически возможных источниках результата и о перемещениях на путях, достигающих очередной инструкции.

| Случай | Статус или источники | Связанные места перемещения v |
|---|---|---|
| then-exit, else-exit | a, z | — |
| then-live, else-live | E_MOVE на 4:7 | 3:15, либо 3:21 соответственно |
| then-live-only | E_MOVE на 5:7 | 3:15 |
| else-live-only | E_MOVE на 5:7 | 4:21 |
| both-live | E_MOVE на 4:7 | 3:15, затем 3:28 |
| both-exit | E_TYPE на 6:1, unreachable statement | — |
| literal-live | E_MOVE на 4:7 при if false | 3:16 |

В последнем случае условие константно и при исполнении перемещение не произошло бы. В текущей статической проверке эта ветвь учитывается. При копировании общей ссылки вместо владельца в случае shared обращение к прежнему имени допустимо.

## Границы и проверка

Все 32 разных исходника совпали с ожиданиями у полного Compiler и в отдельных процессах с JSON. Принято 12, E_TYPE — 10, E_ESCAPE — 4, E_MOVE — 6. Для E_TYPE отдельно зафиксированы причины недостижимости, отсутствия результата и несовпадения типов. При двух ошибках в разных ветвях важен порядок обхода. У dead-inner недостижимая инструкция в первом блоке предшествует проверке типа во втором.

[Прежний проход на Nova](PRECEDENCE.md) вернул «неизвестно» на всех 32 входах при каждой из восьми сборок с GCC и Clang, до и после --opt-ir, с ASan/UBSan и без них. Общий SHA-256 запроса и ответа в обоих запусках `4c866847c7b752a93511b28fac476545688ab4a7f9de21fdc08169a6ca1e2f85`. Санитайзеры применялись к нативной проверке, Python запускался как обычно.

После интеграции [#251](https://github.com/avlbel/nova/pull/251) `11024a1` команда ниже повторена. Вывод совпал побайтно. Дополнительно на временных копиях ожиданий сравнение с full обнаружило шесть подмен. Удалён источник select-true, переставлены источники select-flag и связанные места both-live, удалено связанное место then-live-only, на столбец сдвинута позиция dead-inner и подменена причина при том же коде E_TYPE в literal-missing. Это проверка чувствительности сравнения, все исходные ожидания сохранены.

Для следующего опыта сначала разделить на Nova выход из блока и продолжение, источники результата накапливать по объявлениям. Сверить точную причину и координаты до проверки применимости во всём профиле. У владельцев потребуется отдельное состояние для достигающих перемещений. Примеры не расширяют допуск B4 и не проверяют произвольные циклы. Нативная производительность не измерялась.

Обновление. [Анализ возвратов](FLOW.md) реализован отдельно. Проверка ниже относится к прежнему прямолинейному проходу.

## Повторение

Из compiler/bootstrap в [окружении проекта](../../CLOUD.md). Значение expect — библиотечная часть ответа в формате функции [full](precedence_cases.py). Для успешного исходника здесь проверяется только список источников. В проверке действующего прохода используется отдельное ожидание об отказе от прогноза. Его следует сохранить для старого прохода при сравнении с новым.

```bash
python3 -S - <<'PY'
import json, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import precedence_check as p

rows = [json.loads(line) for line in Path("branch-cases.jsonl").read_text().splitlines()]
assert len({r["id"] for r in rows}) == len({r["source"] for r in rows}) == len(rows) == 32
with tempfile.TemporaryDirectory() as work:
    src = Path(work) / "f.nova"
    directed = []
    for r in rows:
        text, answer = r["source"], r["expect"]
        full = json.loads(json.dumps(p.cases.full(text)))
        assert full == answer, (r["id"], full, answer)
        src.write_bytes(text.encode())
        res = subprocess.run([sys.executable, "-S", "../nova01.py", "--library",
                              "--inspect", "--diagnostics", "json", src], capture_output=True)
        if answer[0] == "ok":
            assert res.returncode == 0 and not res.stderr, r["id"]
            assert json.loads(res.stdout)["f"]["returns_ref_from"] == answer[1], r["id"]
        else:
            assert res.returncode == 1 and not res.stdout, r["id"]
            code, pos, message, related = answer
            assert json.loads(res.stderr) == dict(source=str(src), code=code, pos=pos,
                                                   message=message, related=related), r["id"]
        directed.append((r["id"], text, p.cases.UNKNOWN))
    print(Counter(r["expect"][0] for r in rows))
    for sanitize in (False, True):
        with tempfile.TemporaryDirectory() as root:
            tools = p.names_check.build(Path(root), False, sanitize, p.program, "precedence_probe.c")
            print("sanitize", sanitize, *tools)
            p.check(tools, directed)
PY
```
