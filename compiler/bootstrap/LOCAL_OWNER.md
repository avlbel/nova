# B4. Наблюдаемый контракт локального массива

26 декабря 2026 года по UTC. [План](LOCAL_OWNER_PLAN.md) `9062604`, база `a80dde6`. Это условия будущего переноса из Nova 0.1. Сейчас пример исполняется через штатный компилятор. Принцип размещения описан в [спецификации](../../SPEC-0.1.md#52-размещение), резервирование и лимиты в [руководстве](../NOVA01.md).

## Один владелец и временный доступ

Сохранить текст без начальных пустых строк в owner.nova. Позиции остановок относятся к этому тексту.

```nova
fn add(a:&mut Array<usize>, value:usize) {
    a.push(value)
}
fn size(a:&Array<usize>)->usize {
    return a.len
}
fn count(n:usize, divisor:usize)->usize {
    var a=Array<usize>()
    var i:usize=0
    while i<n {
        add(&mut a,i)
        i=i+1
    }
    a.push(8/divisor)
    var value:usize=size(&a)
    i=0
    while i<a.len {
        value=value*10+a[i]
        i=i+1
    }
    return value
}
fn reuse()->usize {
    var i:usize=0
    var total:usize=0
    while i<4 {
        var a=Array<usize>()
        add(&mut a,i)
        total=total+a[0]
        i=i+1
        if i==1 { continue }
        if i==3 { break }
    }
    return total
}
```

Следующий фрагмент C добавляется в конец полученной библиотеки. Каждую функцию вызываем дважды, чтобы проверить повторное использование стека.

```c
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv) {
    if (argc != 1 && argc != 3) return 1;
    for (int i = 0; i < 2; ++i) {
        size_t value = argc == 1 ? fn_reuse()
          : fn_count((size_t)strtoul(argv[1], NULL, 10),
                     (size_t)strtoul(argv[2], NULL, 10));
        for (size_t j = 0; j < sizeof lanes_Array_0_usize / sizeof *lanes_Array_0_usize; ++j) {
            NStack *s = &lanes_Array_0_usize[j];
            if (s->depth || s->top) return 3;
        }
        printf("%zu\n", value);
    }
    return 0;
}
```

## Ожидания

При вместимости K проверить K = 1, 2, 4. В строках с n из таблицы делитель D равен 0 или 2. Для успешного count пусть q = 8 / D. Результат записывает десятичными цифрами длину и все элементы по порядку. Массив содержит 0…n−1 и q. Для n = 2 и D = 2 получается 3014. Число проверяется дважды. После каждого нормального выхода у обоих стеков нулевая глубина и вершина. Резерв памяти при этом может оставаться выделенным. Имена стеков в наблюдателе относятся к текущему выпуску C и не задают ABI языка.

| Вызов | Первое наблюдение |
|---|---|
| reuse без аргументов | 3, проходы с continue, обычным завершением итерации и break |
| n < K, D = 2 | Две одинаковые строки с ожидаемым результатом |
| n ≤ K, D = 0 | 14:12, zero divisor |
| n = K, D = 2 | 14:5, stack capacity |
| n > K, любой D | 2:5, stack capacity |

Полный стек ещё не даёт права останавливать программу до вычисления аргумента push. Первое переполнение внутри add, напротив, исключает дальнейшие операции. Проверка после нормального выхода не даёт сведений о состоянии стека после аварийного завершения.

### Граница проверки владения

Два отдельных текста для nova01.py --library --check --diagnostics=json. Прочитанный после перемещения a даёт E_MOVE в 3:8 с местом перемещения 2:7. Вызов read во втором тексте даёт E_BORROW в 3:13.

```nova
fn f()->usize{var a=Array<usize>()
let b=a
return a.len}
```

```nova
fn read(a:&mut Array<usize>)->usize{return a.len}
fn f(){var a=Array<usize>()
a.push(read(&mut a))}
```

В [комплекте discard](DISCARD.md) все три текста пока отклонены как B4_PROFILE / body. [Локатор](LOCATIONS.md) указывает на первое объявление локального массива соответственно в 8:5, 1:15 и 2:8. Это не диагностика владения. Даже при поддержке первого примера два отрицательных текста не должны пройти. До переноса полного анализа перемещений допустим явный отказ вне подмножества.

## Воспроизведение из compiler/bootstrap

Нужны Linux x86-64, Python 3.12, GCC, Clang и рантаймы ASan и UBSan. При необходимости задать CLANG_SAN_RESOURCE. Следующая проверка извлекает примеры прямо из документа и ничего не заменяет в проекте.

```python
from pathlib import Path
from itertools import product
from collections import Counter
import json, os, re, resource, signal, subprocess as sp, tempfile

resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
doc = Path("LOCAL_OWNER.md").read_text()
owner, move, loan = re.findall(r"^`{3}nova\n(.*?)^`{3}$", doc, re.M | re.S)
driver, = re.findall(r"^`{3}c\n(.*?)^`{3}$", doc, re.M | re.S)
counts = Counter()
with tempfile.TemporaryDirectory() as work:
    src, app = Path(work)/"owner.nova", Path(work)/"program"
    cmd = ["python3", "-S", "../nova01.py", "--library"]
    for raw, code, pos in ((move, "E_MOVE", "3:8"), (loan, "E_BORROW", "3:13")):
        src.write_text(raw)
        p = sp.run(cmd + ["--check", "--diagnostics=json", src], capture_output=True, timeout=30)
        err = json.loads(p.stderr)
        assert p.returncode == 1 and not p.stdout and (err["code"], err["pos"]) == (code, pos)
        if code == "E_MOVE":
            assert err["related"] == [{"role": "move", "pos": "2:7", "name": "a"}]
    src.write_text(owner)
    for ir in ([], ["--opt-ir"]):
        c = sp.check_output(cmd + ["--emit-c", *ir, src], timeout=30, text=True)
        for cc, static, san, k in product(("gcc", "clang"), (0, 1), (0, 1), (1, 2, 4)):
            flags = [cc, "-std=c11", "-pedantic-errors", "-O2", f"-DNOVA_CAP={k}"]
            if static:
                flags += ["-DNOVA_STATIC_STACKS"]
            if san:
                flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                          "-fno-omit-frame-pointer", "-no-pie"]
                if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            def build(code):
                sp.run(flags + ["-x", "c", "-", "-o", app], input=(code + driver).encode(),
                       check=True, timeout=45)
                if san:
                    data = app.read_bytes()
                    assert b"__asan_" in data and b"__ubsan_" in data
            def check(args, value=None, error=None):
                p = sp.run([app, *map(str, args)], capture_output=True, timeout=10)
                expected = ((-signal.SIGABRT, b"", (error + "\n").encode()) if error else
                            (0, (str(value) + "\n").encode()*2, b""))
                assert (p.returncode, p.stdout, p.stderr) == expected, (flags, args, p)
                counts[error or "ok"] += 1
            build(c)
            check([], 3)
            for n, d in product(range(k+2), (0, 2)):
                if n > k:
                    check([n,d], error="2:5: Nova trap: stack capacity")
                elif not d:
                    check([n,d], error="14:12: Nova trap: zero divisor")
                elif n == k:
                    check([n,d], error="14:5: Nova trap: stack capacity")
                else:
                    check([n,d], int(str(n+1) + "".join(map(str, range(n))) + "4"))
            if k == 4:
                changed = owner.replace("add(&mut a,i)", "add(&mut a,1-i)", 1)
                src.write_text(changed)
                altered = sp.check_output(cmd + ["--emit-c", *ir, src], timeout=30, text=True)
                src.write_text(owner)
                build(altered)
                p = sp.run([app, "2", "2"], capture_output=True, timeout=10)
                assert (p.returncode, p.stdout, p.stderr) == (0, b"3104\n3104\n", b"")
                counts["swapped"] += 1
            if k == 1:
                release = "leave_frame(&v_a.frame);"
                assert c.count(release) == 4
                build(c.replace(release, "(void)0;", 1))
                p = sp.run([app, "0", "2"], capture_output=True, timeout=10)
                assert (p.returncode, p.stdout, p.stderr) == (3, b"", b"")
                counts["lost release"] += 1
print(dict(sorted(counts.items())))
```

Запуск из compiler/bootstrap. Вариант ниже извлекает только сохранённый код проверки. Перед выполнением можно просмотреть полученный файл.

```bash
set -euo pipefail
out=$(mktemp -d)
awk '/^```python$/{on=1; next} /^```$/{on=0} on' LOCAL_OWNER.md > "$out/owner-matrix.py"
python3 -S "$out/owner-matrix.py" | cmp - diagnostic-results/local-owner.txt
```

## Результат на a80dde6

Сначала исправлен контроль кода выхода при ошибке Nova 0.1. Штатный --check возвращает 1 для E_MOVE и E_BORROW. Команда B4 при выходе за профиль возвращает 2. Сами ожидаемые причины, позиции и порядок остановок не менялись.

Изначально результат в `e01cf13` складывал крайние элементы. Этого недостаточно для проверки порядка. По [уточнению](LOCAL_OWNER_PLAN.md#различимость-порядка-после-первой-проверки) `8663f02` в окончательной версии результат кодирует и длину, и каждый элемент. При K = 4, n = 2 и D = 2 во временной копии подставлены 1, 0 вместо 0, 1. Во всех 16 таких контролях результат изменился с 3014 на 3104 при одинаковой сумме. Далее и в [протоколе](diagnostic-results/local-owner.txt) считаются только данные окончательного повтора.

Две выдачи C через обычный путь и --opt-ir, GCC 14.2 и Clang 19.1, два способа резервирования, три ёмкости и два режима инструментации дали 48 сборок. У 24 сборок с санитайзерами проверены оба маркера. Среди 464 запусков было 160 успехов, 160 остановок на делении на ноль, 48 на добавлении вычисленного значения в полный массив и 96 на предыдущем добавлении внутри add. Совпали статус процесса, полный вывод и координаты отказа. В 16 дополнительных сборках при K = 1 в копии C убрано освобождение при выходе из count. Наблюдатель обнаружил все 16 нарушений состояния, вернув 3 до печати результата.

Первая реализация B4 должна уметь различить создание владельца, чтение через заимствование и временный изменяемый доступ. При неизвестном перемещении нужен отказ до выпуска C. Требуются проверка остатка вместимости после вычисления аргумента, восстановление области на каждом нормальном выходе и сравнение с этим эталоном. Помимо этого набора при переносе нужно будет проверить повторное использование после отказа проверки и сохранение остальных диагностик. Прохождение примера не подтверждает поддержку всех 19 файлов, всех перемещений или массивов произвольных типов.
