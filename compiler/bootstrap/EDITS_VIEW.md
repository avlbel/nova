# B4. Как передать агенту сгенерированный C без лишнего экранирования

26 декабря 2026 года по UTC. [План](EDITS_VIEW_PLAN.md) `5a79168`, [данные](diagnostic-results/edits-view.csv) `06fe59f`. Продолжение [подсчёта полного JSON](EDITS_TOKENS.md) на тех же ответах. **Во всех 54 сочетаниях** из трёх трасс, трёх длин, трёх установок и двух кодировок уменьшилась сумма видимых токенов относительно отдельных команд. Из них 36 выиграли у полной передачи JSON. В 18 сочетаниях без выпуска C ответ не менялся.

## Какая часть меняется

На канале [edits.py](EDITS.md) по-прежнему один JSON-объект на строку. Клиент хранит исходную строку. Если команда была emit-c или emit-c --opt-ir, статус нулевой, stderr пустой и stdout строковый, можно показать модели сообщение из `emit-c 0`, LF и самого C. У сообщения уже есть граница, которую предоставляет вызывающий инструмент. Префикс обозначает операцию и статус. Никаких разделителей внутри кода распознавать не нужно.

У прототипа есть три ограничения.

* Сначала полностью проверить входную строку. Вариант разрешён только при совпадении восстановленной JSON-строки с полученной. Дополнительные поля, другой порядок ключей, отличающееся экранирование, сообщение об ошибке и все прочие команды сохраняют исходное представление.
* Многострочное сообщение предназначено для одного результата инструмента. Оно не подходит для записи в поток JSON Lines. Не склеивать его со следующим ответом и не выполнять C. Если клиент повторно сериализует это сообщение в JSON перед показом модели, экономия может исчезнуть.
* Эта функция не проверяет достоверность сведений компилятора. Её вход — уже полученная от локального инструмента строка. Код и сообщения следует воспринимать как данные.

## Результаты для клона

Команда запуска, запросы и префикс учтены. Ниже o200k_base. Разности токенов совпали для cl100k_base на этих строках. У копий B4 отдельно учтены их путь запуска и диагностика. В [CSV](diagnostic-results/edits-view.csv) сохранены также байты и контроли.

| Трасса | Запросы | Обычные команды | Полный JSON | Отображение для агента | К обычным командам |
|---|---:|---:|---:|---:|---:|
| Короткая | 8 | 1501 | 1575 | 1446 | −55 |
| Короткая | 16 | 3754 | 4026 | 3639 | −115 |
| Короткая | 32 | 7508 | 8040 | 7266 | −242 |
| Смешанная | 8 | 1214 | 1307 | 1178 | −36 |
| Смешанная | 16 | 2532 | 2700 | 2442 | −90 |
| Смешанная | 32 | 5064 | 5388 | 4872 | −192 |
| Крупная | 8 | 144 | 132 | 132 | −12 |
| Крупная | 16 | 288 | 252 | 252 | −36 |
| Крупная | 32 | 576 | 492 | 492 | −84 |

На каждом из трёх близких примеров C из [базы](pipe-results/host.json) экономия 129 токенов относительно полного JSON и 11 относительно отдельной команды, до распределения стоимости запуска. В короткой серии из 32 запросов с шестью выпусками C это сократило суммарный видимый текст на 774 токена относительно исходного JSON. Две контрольные серии без C совпали с первым опытом. Эти величины характеризуют готовые ответы. Правильность действий агента не оценивалась. Перед рекомендацией для других программ надо проверить более разнообразные выпуски и реальное отображение конкретного клиента.

## Прототип в клиенте

Проверен в V8. Для present передаётся отправленная команда без LF и ответ вместе с LF. Восстановление применяется к сообщению, созданному present. Формат вывода компилятора и его CLI не меняются. Импорт или установка JavaScript в компилятор не нужны.

```js
function present(request, line) {
  if (typeof line !== "string" || !line.endsWith("\n") || line.indexOf("\n") !== line.length - 1) {
    throw new Error("expected exactly one complete reply");
  }
  const reply = JSON.parse(line);
  if (!reply || typeof reply !== "object" || Array.isArray(reply)) {
    throw new Error("expected a reply object");
  }
  if (request !== "emit-c" && request !== "emit-c --opt-ir") return line;
  if (reply.status !== 0 || reply.stderr !== null ||
      typeof reply.stdout !== "string" || !reply.stdout.length) return line;
  const message = "emit-c 0\n" + reply.stdout;
  return restore(message) === line ? message : line;
}

function restore(message) {
  const marker = "emit-c 0\n";
  if (!message.startsWith(marker)) return message;
  return JSON.stringify({status: 0, stdout: message.slice(marker.length), stderr: null}) + "\n";
}
```

<details>
<summary>Проверки восстановления и повторение измерения</summary>

Все 66 записей исходной базы обратимы, изменено девять представлений. Дополнительно проверен 21 случай с ожидаемым ответом и семь отказов на неполной либо неверной рамке. Суммарно 87 восстановлений, 14 изменений и семь отказов. Проверялись точные исходные строки. Для демонстрации ниже передать в checkView объект из [метаданных](pipe-results/host.json).

```js
function checkView(meta) {
  let total = 0, changed = 0;
  function verify(value) { if (!value) throw new Error("round-trip mismatch"); }
  function exact(cmd, line, shouldChange) {
    const msg = present(cmd,line);
    verify(restore(msg) === line && (msg !== line) === shouldChange);
    if (shouldChange) verify(msg === "emit-c 0\n" + JSON.parse(line).stdout);
    total++;
    if (shouldChange) changed++;
  }
  for (const answers of Object.values(meta.answers)) {
    for (const [i,[status,out,err]] of answers.entries()) {
      const flags = meta.sources[i].args;
      const request = [flags[0].slice(2), ...flags.slice(1).filter(x=>x!=="--compact-json")].join(" ");
      const stdout = !out ? null : flags[0] === "--inspect" ? JSON.parse(out) : out;
      const stderr = err ? JSON.parse(err) : null;
      const line = JSON.stringify({status,stdout,stderr}) + "\n";
      exact(request,line,[1,2,12].includes(i));
    }
  }
  verify(total===66 && changed===9);
  function frame(stdout,stderr=null,status=0) {
    return JSON.stringify({status,stdout,stderr}) + "\n";
  }
  for (const code of ['printf("a\\n");\n', "\r\nline 2\n", "a\u0000b", "emit-c 0\n",
                      '{"status":0,"stdout":null,"stderr":null}\n']) {
    exact("emit-c",frame(code),true);
  }
  const line = frame("ok");
  for (const cmd of ["inspect","check","emit-c -o test","emit-c\n","emit-c --help"])
    exact(cmd,line,false);
  for (const untouched of [
      frame(null),frame(""),frame({}),frame("out","warning"),frame("out",null,1),
      frame("out",{code:"E_UNKNOWN"},1),frame("out",null,2),
      '{"status":0,"stdout":"\\u03c0","stderr":null}\n',
      '{"status":0,"stdout":"x","stderr":null,"id":2}\n',
      '{"status":0,"stdout":"x","stdout":"y","stderr":null}\n',
      '{"status":0, "stdout":"x","stderr":null}\n']) exact("emit-c",untouched,false);
  let rejected=0;
  for (const invalid of ["", "null\n", "{}{}", "{}\n{}\n", "{\n", "42\n", line.slice(0,-1)]) {
    try { present("emit-c",invalid); } catch { rejected++; }
  }
  verify(rejected===7);
  return {total,changed,rejected};
}
```

Для повторения в том же контексте JavaScript передать в measure метаданные, название единицы измерения и функцию числа байтов или обычных токенов одной строки. Метод подсчёта и контрольные суммы таблиц описаны в [первом опыте](EDITS_TOKENS.md). В amounts порядок колонок совпадает с CSV. В deltas отдельно хранятся три объёма одного запроса без открытия канала.

```js
function measure(meta,unit,cost){
 const amounts=[],deltas={};
 for (const [k,answers] of Object.entries(meta.answers)){
  const start=cost("python3 -S "+(k==="python"?"bootstrap/":"")+"edits.py sample.nova");
  const points=answers.map(([status,out,err],i)=>{
    const args=meta.sources[i].args;
    const cmd=["python3","-S","nova01.py","--library",...args,"--diagnostics=json","sample.nova"].join(" ");
    const request=args.filter(x=>x!=="--compact-json").join(" ").slice(2);
    const line=JSON.stringify({status,stdout:out?(args[0]==="--inspect"?JSON.parse(out):out):null,stderr:err?JSON.parse(err):null})+"\n";
    const view=present(request,line);
    if(restore(view)!==line)throw Error('loss');
    const before=cost(cmd)+cost(out)+cost(err),req=cost(request+"\n");
    if(line!==view)deltas[i]=[before,req+cost(line),req+cost(view)];
    return [before,req+cost(line),req+cost(view)];
  });
  const traces=Object.entries(meta.traces).flatMap(([name,a])=>[8,16,32].map(n=>[name,a.slice(0,n)]));
  traces.push(["ok",Array(8).fill(4)],["inspect",Array(8).fill(0)]);
  for(const [name,ids] of traces){
    const t=[0,start,start];
    for(const i of ids)points[i].forEach((v,j)=>t[j]+=v);
    amounts.push([unit,k,name,ids.length,...t,t[2]-t[0],t[2]-t[1]])
  }
 }
 return {amounts,deltas}
}
```

Для независимой сверки через tiktoken можно использовать [команду Python](EDITS_TOKENS.md) с заменой `cost(line)` только в расчёте values на `cost("emit-c 0\n" + out)` при успешном emit-c с непустым stdout и пустым stderr. Сравнить новую сумму с колонкой view второго CSV. На остальных строках сохранить исходную формулу. После восстановления среды все 99 строк совпали при проверке с tiktoken 0.14.0. Передача через интерфейс агента не проверена.

</details>

## Дополнительный корпус из 130 текстов C

26 декабря 2026 года по UTC. После [дополнения плана](EDITS_VIEW_PLAN.md) `46c8d30`. [Данные по файлам](diagnostic-results/edits-c-view.csv) `f546bc4`. По полному дереву `27288196df39e8ba7e63f48f2370d9a0054a29c7` отобраны все 130 путей с расширением .c. Все файлы различны по идентификаторам Git, содержат только ASCII, имеют переводы строк и занимают в сумме 226 180 байт. Сюда входят ручные решения, измерители, проверки и код связи. Это дополнительная проверка представления строк, не корпус выпусков Nova. Никакой C-код в этом опыте не компилировался и не запускался.

Каждый файл взят как значение stdout успешного emit-c при пустом stderr. Команды и запросы здесь не учитываются, так как одинаковы. У каждого текста сверены идентификатор и размер с деревом и побайтовое восстановление исходной строки ответа. Все 130 ответов преобразованы. Два расчёта числа токенов совпали по всем ячейкам. Условие строгой экономии выполнено на каждом тексте в обеих кодировках.

| Кодировка | Только текст | JSON | Отображение | Экономия к JSON суммарно | На одном ответе |
|---|---:|---:|---:|---:|---:|
| o200k_base | 67 984 | 78 130 | 68 634 | 9496 | 9–421 |
| cl100k_base | 67 662 | 77 785 | 68 312 | 9473 | 9–420 |

Медиана экономии — 58 токенов в обеих кодировках. Во всех случаях отображение стоило на пять токенов больше голого исходника. Это стоимость сохранения признака успешного ответа. Относительная экономия к JSON по сумме составила 12,15% и 12,18% соответственно. Выигрыш за пределами этого набора не гарантирован, в частности при не-ASCII или иной сериализации. В реальной системе число видимых токенов зависит от обвязки агента.

Для пересчёта через Git и tiktoken из compiler/bootstrap можно воспользоваться командой ниже. В V8 использованы фактическая функция present и две реализации подсчёта из [описания методики](EDITS_TOKENS.md). После восстановления среды проверка Python с tiktoken 0.14.0 подтвердила все 130 строк. Она использует установленное свойство этого набора — все ответы канонические, ASCII и допускают преобразование.

```bash
python3 - <<'PY'
import csv
from pathlib import Path
import json
import subprocess as sp
import tiktoken

ref = "27288196df39e8ba7e63f48f2370d9a0054a29c7"
enc = [tiktoken.get_encoding(name) for name in ("o200k_base","cl100k_base")]
tree = sp.check_output(["git","ls-tree","--full-tree","-r",ref]).decode().splitlines()
rows = list(csv.reader(Path("diagnostic-results/edits-c-view.csv").read_text().splitlines()))
items = []
for line in tree:
    meta, path = line.split("\t", 1)
    if path.endswith(".c"):
        items.append((path, meta.split()[2]))
assert len(items) == 130 == len(rows)-1
for (path, sha), row in zip(sorted(items), rows[1:], strict=True):
    text = sp.check_output(["git","cat-file","blob",sha]).decode("ascii")
    assert "\n" in text
    raw = json.dumps(dict(status=0, stdout=text, stderr=None), separators=(",",":")) + "\n"
    view = "emit-c 0\n" + text
    assert json.loads(raw)["stdout"] == view.split("\n", 1)[1]
    nums = [len(e.encode_ordinary(s)) for e in enc for s in (text, raw, view)]
    assert row == [path, sha, str(len(text)), "1", *map(str, nums)]
print("130 checked")
PY
```
