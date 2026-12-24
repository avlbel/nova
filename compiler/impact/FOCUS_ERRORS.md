# Адресная сводка при ошибке в файле проекта

24 декабря 2026 года по UTC. [Дополнение к плану](FOCUS_FILES_PLAN.md) `c7b52f8`. [Данные](focus-errors.csv). Тот же [срез](../bootstrap/REFS_CORPUS.md) и CLI, что в [основной серии](FOCUS_FILES.md). Здесь только остальные 41 файл. В их числе части библиотек, которые обычно проверяются вместе с другими исходниками.

## Что удалось узнать

- На 28 E_TYPE и 2 E_SYNTAX нет частичного отчёта. Для 11 E_UNKNOWN возвращается статус unknown всей программы, даже когда ответ по целевому имени состоит только из проверенной сводки. Во всех 159 вызовах сохранены код 1 и исходная диагностика в stderr. Для заведомо отсутствующего имени проверялся пустой stdout на всех 41 файлах.
- В 11 частичных отчётах нашлись 36 функций. Для трёх проверенных запросы дешевле полного компактного отчёта в обеих кодировках. Для 33 функций с неизвестными эффектами адресный отчёт сохраняет объяснение через вызываемые функции до места с неизвестным именем. Максимум две записи в таком объяснении. 29 из 33 запросов дешевле в обеих кодировках. Цель для подсчёта известна заранее, в проверке её берём из полной сводки.
- Пример, o200k_base, включая команду и ошибку. Для [utf8_width](../bootstrap/literals.nova) 160 токенов против 271. Для [project](../versus_c/flights/projected.nova) 155 против 170 и для [decimal](../versus_c/flights/query.nova) 149 против 164. У [csv_into](../versus_c/csv/study/before.nova) одно неизвестное обращение, и 137 токенов с выбором имени против 128 за весь компактный отчёт.
- Гипотеза о наличии хотя бы одной более дешёвой проверенной цели подтверждена. Критерии основной серии не изменялись. Прогноз работы агента, достоверность неизвестных эффектов и исправление программ в эту серию не входят.

| Группа | Целей | Дешевле | Медиана доли o200k_base | Медиана доли cl100k_base |
|---|---:|---:|---:|---:|
| checked | 3 | 3 | 90,9% | 91,4% |
| unknown | 33 | 29 | 58,5% | 61,0% |

Отношение (request + answer + stderr) / (cmd + packed + stderr). В [CSV](focus-errors.csv) одна строка на сочетание цели и кодировки. Для отказов одна строка на файл с отпечатками и без оценки стоимости. Состав checked, статус, отпечаток, адресуемое имя и цепочка unknown проверены независимым выбором полей из полного отчёта. Сверена точная сериализация. Наличие частичного отчёта не отменяет первую ошибку.

## Воспроизведение

Из compiler/impact. Нужен полный клон и tiktoken 0.14.0 с o200k_base и cl100k_base. Скрипт использует тот же [код подготовки](focus_files.py), проверяет все байты и записывает временный файл. Сохранённые результаты не меняются.

```bash
set -euo pipefail
out=$(mktemp -d)
python3 - > "$out/errors.csv" <<'PY'
import csv, json, subprocess as sp, sys, tempfile
from pathlib import Path
import tiktoken
from focus_files import LIST, CMD, ENCODINGS, git, digest, compact, prepare

assert __debug__
enc = {key:tiktoken.get_encoding(key) for key in ENCODINGS}
rows = [r for r in csv.DictReader(LIST.open()) if r["compiler"] != "ok"]
assert len(rows) == 41

def invoke(cmd):
    p = sp.run([sys.executable,*cmd.split()[1:]], cwd=folder, env={"PATH":""},
               capture_output=True, timeout=30)
    assert p.returncode == 1 and p.stderr
    return p.stdout.decode(), p.stderr.decode()

def select(doc,name):
    known,missing = {},{}
    if name in doc["checked"]:
        known[name] = doc["checked"][name]
    else:
        cur = name
        while cur not in missing:
            r = doc["unknown"][cur]
            missing[cur] = r
            assert r["unknown_effects"] is True
            if r["reason"] == "missing":
                assert r["callee"] not in names
                break
            assert r["reason"] == "dependency"
            cur = r["callee"]
        else:
            raise AssertionError("cycle")
    return dict(status="unknown",sha256=doc["sha256"],focus=name,
                checked=known,unknown=missing)

out = csv.writer(sys.stdout,lineterminator="\n")
out.writerow("path code sha256 error_sha full_sha name group depth answer_sha encoding cmd packed request answer stderr".split())
with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    prepare(folder)
    for row in rows:
        path, blob = row["path"], row["blob"]
        assert git("rev-parse","3284d96:"+path).decode().strip() == blob
        data = git("cat-file","blob",blob)
        assert len(data) == int(row["bytes"])
        (folder/"sample.nova").write_bytes(data)
        plain, error = invoke(CMD.replace(" --partial",""))
        assert not plain and json.loads(error)["code"] == row["compiler"]
        full, message = invoke(CMD)
        assert message == error
        head = [path,row["compiler"],digest(data.decode()),digest(error),digest(full)]
        bogus = "NoSuchFunctionForNovaTest"
        assert invoke(CMD+" --focus "+bogus) == ("",error)
        if not full:
            out.writerow([*head,"","refusal",*([""]*8)])
            continue
        doc = json.loads(full)
        assert row["compiler"] == "E_UNKNOWN" and doc["status"] == "unknown"
        assert doc["sha256"] == head[2] and doc["unknown"]
        names = set(doc["checked"]) | set(doc["unknown"])
        assert bogus not in names and not (set(doc["checked"]) & set(doc["unknown"]))
        for name in sorted(names):
            assert name.isidentifier()
            request = CMD+" --focus "+name
            item = select(doc,name)
            answer = compact(item)
            assert invoke(request) == (answer,error)
            group = "checked" if item["checked"] else "unknown"
            for key,tokenizer in enc.items():
                costs = [len(tokenizer.encode_ordinary(s))
                         for s in (CMD,compact(doc),request,answer,error)]
                out.writerow([*head,name,group,len(item["unknown"]),digest(answer),key,*costs])
PY
python3 -S - "$out/errors.csv" <<'PY'
from statistics import median
from collections import Counter
import csv,sys
rows=list(csv.DictReader(open(sys.argv[1])))
files={r["path"]:r for r in rows}
assert len(files)==41
print("files",Counter((v["code"],bool(v["name"])) for v in files.values()))
for enc in ("o200k_base","cl100k_base"):
    for kind in ("checked","unknown"):
        group=[r for r in rows if r["encoding"]==enc and r["group"]==kind]
        if not group:
            print(enc,kind,0)
            continue
        cost=lambda r,*fields:sum(int(r[k]) for k in (*fields,"stderr"))
        ratios=[cost(r,"request","answer")/cost(r,"cmd","packed") for r in group]
        print(enc,kind,len(group),len({r["path"] for r in group}),sum(x<1 for x in ratios),
              min(ratios),median(ratios),max(ratios),max(int(r["depth"]) for r in group))
        print("worst",[(r["path"],r["name"]) for r,x in zip(group,ratios) if x==max(ratios)][:2])
PY
cmp "$out/errors.csv" focus-errors.csv
```
