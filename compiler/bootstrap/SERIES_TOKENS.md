# B3. Быстрый пакет и объём контекста

Продолжение — [сравнение на новых входах и подключение двух команд](COMPACT_REPLY.md).

24 декабря 2026 года по UTC. Код `18d426e`, [план исходного подсчёта](SERIES_TOKENS_PLAN.md) `e8a34a8`, [дополнительная гипотеза](SERIES_NESTED_PLAN.md) `5df80e0`. После [измерения времени](SERIES.md). **Общий процесс экономит время на нескольких файлах. Текущий формат пакета увеличивает объём передаваемого текста.** Для уменьшения контекста отдельно стоит проверять компактное представление сводок.

## Сравнение на файлах проекта

На одних и тех же 120 файлах выполнены 120 отдельных команд или восемь вызовов series.py по 16 имён, в последнем восемь. Команды на базе Python начинаются с `python3 -S`. Текст команды получен через shlex.join без завершающего перевода строки. Реальный процесс запускался тем же интерпретатором по абсолютному пути. Вывод каждого процесса включает все переводы строк. В каждом вызове отдельно токенизированы команда, stdout и stderr через tiktoken 0.14.0, encode_ordinary. Для каждого ответа проверены путь, статус и оба потока. Для четырёх временных групп совпали размер и контрольные суммы из серии. Подсчёт включает ошибки. Не учитываются внешние поля инструмента, диалог, исходники, обучение, повторные запросы и стоимость исправления. Входные и выходные токены сложены без весов. Это характеристика видимого текста.

### Первая проверка

[Исходные данные](diagnostic-results/series-tokens.txt). Суммы по файлам. В столбцах с двумя числами сначала o200k_base, затем cl100k_base.

| Режим | Отдельные команды | Их ответы | Команды пакета | Их ответы | Разница суммы |
|---|---:|---:|---:|---:|---:|
| check | 2 400 | 1 204 / 1 230 | 536 | 3 418 / 3 339 | +9,7% / +6,7% |
| inspect | 2 400 | 23 096 / 22 473 | 536 | 31 379 / 30 281 | +25,2% / +23,9% |

На шести успешных проверках из временной серии 104 токена отдельных команд с пустым ответом. Пакет требует 15 токенов на команду и 92 / 86 на ответ. Даже знак разницы зависит от кодировки. На шести запросах info в сумме 757 / 752 против 932 / 910. На ошибке в первом файле и двух повторах small — 77 против 82 / 79. Сокращения запросов недостаточно для общего выигрыша.

На хосте дополнительно свернули каждую запись в массив из статуса и двух строк. Имя восстановлено из списка аргументов. Этот контроль требует совпадения порядка и знания всех имён. Ответ check уменьшился относительно пакета на 44,4% / 43,1%, inspect только на 5,1% / 5,0%. Порог 15% по обоим режимам провален. Убирать путь по этим результатам не предлагаем.

### Дополнительная проверка

[Второй подсчёт](diagnostic-results/series-nested.txt) сформулирован после первого. Для inspect полный JSON сводки уже отформатирован с отступами и снова экранируется в строке пакета. Вариант на хосте сохраняет ключи и путь, пустой поток представляет как null. Если текст является объектом JSON и обратное форматирование восстанавливает его целиком, передаём компактный вложенный объект. Иначе сохраняем исходную строку. Обе исходные строки побайтно восстановлены для всех записей. Проверены и дополнительные контроли с ошибкой чтения, Unicode, повторяющимся ключом и нестандартным форматированием.

| Видимые токены команд и ответов | o200k_base | cl100k_base |
|---|---:|---:|
| check, отдельные | 3 604 | 3 630 |
| check, пакет | 3 954 | 3 875 |
| check, вложенные объекты | 4 017 | 4 043 |
| inspect, отдельные | 25 496 | 24 873 |
| inspect, пакет | 31 915 | 30 817 |
| inspect, вложенные объекты | 17 762 | 16 819 |
| inspect, отдельные с компактным JSON на хосте | 17 513 | 16 570 |

Для inspect видимый объём с вложенными объектами меньше исходного у отдельных команд на 30,3% / 32,4%. Порог 15% пройден. Для check вложение невыгодно. В [дополнительном контроле](diagnostic-results/series-compact.txt) после этого подсчёта тем же способом уплотнены ответы отдельных команд. Для inspect результат оказался ещё на 249 токенов меньше в каждой кодировке. Основная экономия воспроизводится без смены процесса. Вклад удаления отступов и повторного экранирования отдельно не выделялся. Хосту нужно знать, как восстановить исходное форматирование.

Это стенд над готовым ответом. Формат команд, объём реального трафика процесса и результаты агента не меняются. Перенос в инструмент требует проверки на других файлах, времени обработки, реакции агента на ошибки и цены успешной правки. Прямой перенос на check не обоснован.

## Повторение

Из compiler/bootstrap в полном клоне с Python 3.12 и tiktoken 0.14.0, с локальным кешем двух кодировок. На хосте Python используется отдельная копия штатного компилятора. Форма результата — группа, кодировка, число путей, число пакетных вызовов, отдельные команды, отдельные ответы, пакетные команды, пакетные ответы, массивы без пути, вложенные объекты и компактные отдельные ответы. Для первого опыта читать первые девять полей, для второго десять. Полный вывод можно сравнить с файлом series-compact.txt. Опыты по времени не запускаются.

```bash
python3 - <<'PY'
from collections import Counter
import json, os, shlex, shutil, tempfile
from pathlib import Path
import tiktoken
import series_run as lab

c = lab.check
meta = json.loads(Path("series-results/host.json").read_text())["memory"]
env = dict(os.environ, PYTHONHASHSEED="0")
encodings = ["o200k_base", "cl100k_base"]
enc = {name: tiktoken.get_encoding(name) for name in encodings}
assert __debug__
print("tiktoken", tiktoken.__version__)


def render(value, stream):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    assert isinstance(value, dict)
    fmt = dict(indent=2) if stream == "stdout" else dict(separators=(",", ":"))
    return json.dumps(value, **fmt) + "\n"


def field(text, stream):
    if not text:
        return None
    if text.startswith("{"):
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            return text
        if isinstance(value, dict) and render(value, stream) == text:
            return value
    return text


def nested(rows):
    streams = ("stdout", "stderr")
    values = [dict(r, **{k: field(r[k], k) for k in streams}) for r in rows]
    wire = "".join(json.dumps(v, separators=(",", ":")) + "\n" for v in values)
    back = [dict(v, **{k: render(v[k], k) for k in streams})
            for v in map(json.loads, wire.splitlines())]
    assert back == rows
    return wire


for text in ("", " null ", "false", "42", '"строка"', "Ошибка\n2", "[1,2]\n",
             "{bad", '{"a":1, "b":"B"}\n', '{"x":1,"x":2}\n',
             '{"k":{"nested":null}}\n', "{\r\n}\r\n"):
    nested([dict(source="путь 🙂", status=1, stdout=text, stderr=text)])

def count(group, mode, paths):
    assert paths
    totals = {name: Counter() for name in enc}
    calls = 0

    def add(key, data):
        for name, tokenizer in enc.items():
            totals[name][key] += len(tokenizer.encode_ordinary(data))

    for start in range(0, len(paths), c.LIMIT):
        names = paths[start:start+c.LIMIT]
        calls += 1
        refs = []
        for name in names:
            add("plain_cmd", shlex.join(["python3", "-S", *c.single(mode, name)]))
            row = c.reference(folder, env, mode, name)
            refs.append(row)
            add("plain_out", row["stdout"])
            add("plain_out", row["stderr"])
            for stream in ("stdout", "stderr"):
                obj = field(row[stream], stream)
                if isinstance(obj, dict):
                    compact_plain = json.dumps(obj, separators=(",", ":")) + "\n"
                    assert render(json.loads(compact_plain), stream) == row[stream]
                    add("minified", compact_plain)
                else:
                    add("minified", row[stream])
        args = [c.SCRIPT, mode, *names]
        add("cmd", shlex.join(["python3", "-S", *args]))
        p = c.invoke(folder, env, args)
        assert not p.returncode and not p.stderr
        rows = c.parse(p.stdout)
        assert rows == refs
        if group in lab.TIMED:
            assert lab.digest(rows) == meta["responses"][group]
            assert len(p.stdout) == meta["sizes"][group]["collect"]
        add("out", p.stdout.decode())
        compact = "".join(json.dumps([r["status"], r["stdout"], r["stderr"]],
                                     separators=(",", ":")) + "\n" for r in rows)
        decoded = [dict(source=path, status=r[0], stdout=r[1], stderr=r[2])
                   for path, r in zip(names, map(json.loads, compact.splitlines()), strict=True)]
        assert decoded == refs
        add("compact", compact)
        add("nested", nested(rows))
    for name in enc:
        t = totals[name]
        print(group, name, len(paths), calls, *(t[k] for k in
              ("plain_cmd", "plain_out", "cmd", "out", "compact", "nested", "minified")), flush=True)


with tempfile.TemporaryDirectory() as work:
    folder = Path(work) / "python"
    c.cli.host.build(folder, None)
    shutil.copyfile(c.HERE / c.SCRIPT, folder / c.SCRIPT)
    for name, data in lab.sources().items():
        (folder / name).write_bytes(data)
    missing = c.reference(folder, env, "inspect", "нет файла 🙂")
    assert missing["status"] == 1 and missing["stderr"]
    nested([missing])
    for g in lab.TIMED:
        count(g, *lab.GROUPS[g])
    count("error-first", "check", ["early", "small", "small"])
    files = []
    for i, (_, text) in enumerate(c.cases.files()):
        name = f"doc{i}.nova"
        files.append(name)
        (folder / name).write_bytes(text.encode())
    for mode in c.MODES:
        count(mode, mode, files)
PY
```
