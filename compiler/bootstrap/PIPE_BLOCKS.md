# B4. Достаточно ли 24 раундов для приёмки

26 декабря 2026 года по UTC. [План](PIPE_BLOCKS_PLAN.md) `88da170`. Повторный анализ **только [полной серии #295](PIPE_COST.md)** на `2728819`. На 24 раундах результат по времени и памяти устойчив во всех шести парах блоков. Результат по A/A неустойчив во всех шести. Для решения о [пользовательском инструменте](EDITS.md) по-прежнему нужны его собственные данные.

## Как читать результаты

В каждом блоке 12 последовательных раундов, по одному запуску каждой из 12 меток на каждой позиции для обоих порядков. A — раунды 0–11, B — 12–23, C — 24–35, D — 36–47. Состав трасс, время до завершения процессов и пороги взяты из [первого плана](PIPE_COST_PLAN.md). Сохраняли раунды целиком. В каждом срезе 54 сочетания из трёх установок, трёх трасс, трёх длин 8, 16, 32 и двух порядков. Проверки проводились до округления.

| Раунды каждого порядка | Блоки | Зачтено из 54 | Максимум отношения времени | Максимум отношения пиков |
|---:|---|---:|---:|---:|
| 12 | A / B / C / D | 40 / 41 / 40 / 43 | 0,652940 | 1,180189 |
| 24 | AB | 50 | 0,641164 | 1,180098 |
| 24 | AC | 52 | 0,639040 | 1,180098 |
| 24 | AD | 50 | 0,635352 | 1,180098 |
| 24 | BC | 53 | 0,611797 | 1,180058 |
| 24 | BD | 50 | 0,611797 | 1,180078 |
| 24 | CD | 50 | 0,613091 | 1,180078 |
| 36 | ABC / ABD / ACD / BCD | 54 / 53 / 53 / 52 | 0,638484 | 1,180098 |
| 48 | ABCD | 54 | 0,630932 | 1,180058 |

В каждой строке максимум по всем перечисленным срезам, сочетаниям и двум парам. В сравнениях метода с отдельными процессами ни одна медиана не вышла за 0,85 по времени или 1,25 по памяти. Все отклонения относятся к времени идентичных команд при допустимом отношении повтора к первому запуску от 0,90 до 1,10. Пересчёт 48 раундов даёт исходное решение для всех 108 строк, включая короткие префиксы.

В шести срезах по 24 раунда обнаружено 20 отклонений в 13 разных сочетаниях. Из них 16 у повторов pipe и четыре у повторов fresh. По трассам 13 на короткой, пять на смешанной и два на крупной. Например, в CD для короткой трассы из восьми запросов у Python в порядке ab вышли за рамки сразу оба повтора, 0,854882 и 0,883173 с округлением. Поэтому число отклонений может превышать число незачтённых сочетаний. Пары блоков перекрываются. По ним нельзя оценивать вероятность провала следующего запуска как по шести независимым испытаниям.

Добавление третьего блока устранило все отклонения только в ABC. Это один из четырёх вариантов. Выбор лучшей комбинации после просмотра результатов дал бы вводящий в заблуждение вывод о достаточности 36 раундов.

### Сдвиг между половинами

Для каждой метки и каждого сочетания взяли медиану абсолютного времени CD и разделили на медиану AB. Ниже диапазоны по всем 54 сочетаниям, а не медианы парных отношений. Это дополнительное наблюдение, не критерий приёмки.

| Метка | Минимум | Медиана | Максимум | Вне 0,90–1,10 |
|---|---:|---:|---:|---:|
| fresh | 0,9330 | 0,9904 | 1,1167 | 2 |
| fresh2 | 0,8892 | 0,9929 | 1,0835 | 2 |
| pipe | 0,8079 | 1,0061 | 1,1285 | 5 |
| pipe2 | 0,8147 | 1,0052 | 1,1312 | 6 |

Медианы близки к единице, но величина сдвига для отдельных сочетаний заметна. Установить причину, например частоту ядра или влияние соседних процессов, по этим записям нельзя.

## Что делать дальше

Не считать результатом неполные данные прерванной серии. Сохранить критерии [EDITS_PLAN.md](EDITS_PLAN.md) и явно показывать оба контроля. Для будущей отдельной репликации на фиксированной машине разумно предусмотреть 48 раундов с заранее заданным окончанием. Удовлетворительной устойчивости всех меньших срезов этот опыт не показал. Если для полного замера доступны только короткие интервалы, сначала определить правила перезапуска и хранения целых блоков. Нельзя молча объединять два запуска или отбрасывать неудачные повторы.

## Воспроизведение

[CSV](pipe-results/run.csv) с идентификатором файла Git `ba561f321603bd453f1dc4d3897531b312ded71e` и [отчёт](pipe-results/report.txt) получены через GitHub. Все 20 736 точек проверены по комплектности, типам, положительности, обращению очереди и балансу слотов. Проверено постоянство идентификатора пакета у каждого набора. Полное восстановление пакетов по исходникам делает отдельный [первичный аудит](pipe_audit.py). С опубликованными медианами сверены 14 чисел каждой из 108 строк до половины единицы последнего разряда. Сверка отвергла 11 специально повреждённых копий в памяти, включая потерю, дублирование, перестановку, неверный пик, подмену медианы и решения.

Расчёт выполнен в V8 после отключения машины. Ниже приведены те же функции и обёртка для запуска из compiler/bootstrap через Node.js. После восстановления среды вывод Node.js с чтением локальных файлов совпал с приведённым ниже. В конце вывода каждая строка называет блоки, порядок, установку, трассу, число запросов, отклонившуюся метрику и значение. Значения округлены для показа.

<details>
<summary>Расчёт и полный перечень отклонений</summary>

```bash
node <<'JS'
const fs = require("node:fs");
function analyze(csv, report) {
  function check(flag, text) {
    if (!flag) throw new Error(text);
  }
  function median(xs) {
    const a = [...xs].sort((x, y) => x - y);
    check(a.length > 0 && a.length % 2 === 0, "odd sample");
    return (a[a.length/2-1] + a[a.length/2]) / 2;
  }
  const lines = csv.trimEnd().split("\n"), table = new Map(), hashes = new Map();
  check(lines.shift() === "order,round,trace,size,key,mode,ns,first_ns,peak_kib,client_kib,packet", "header");
  check(lines.length === 20736, "length");
  const modes = ["fresh","pipe","fresh2","pipe2"], names = ["short","mixed","large"];
  const sizes = [1,2,4,8,16,32], keys = ["python","gcc","clang"];
  let maxClient = 0, minChild = Infinity, calls = 0;
  const slots = new Set(), labels = [], queues = new Map();
  for (const [i,line] of lines.entries()) {
    const row = line.split(",");
    const [order,r,t,n,k,m,total,first,rss,client,h] = row;
    const turn = Math.floor(i/432), pos = i % 12;
    const group = t + " " + n, mode = modes.indexOf(m);
    check(row.length === 11 && turn === +r && order === (i%432<216 ? "ab" : "ba"), "round");
    check(keys.includes(k) && names.includes(t) && sizes.includes(+n) && mode >= 0, "label");
    check([n,r,total,first,rss,client].every(v => /^\d+$/.test(v) && Number.isSafeInteger(+v)), "number");
    check(+total >= +first && +first > 0 && +rss > +client && +client > 0, "point");
    maxClient = Math.max(maxClient, +client);
    minChild = Math.min(minChild, +rss);
    calls += +n;
    const hashKey = [group,k].join("/");
    if (!hashes.has(hashKey)) hashes.set(hashKey,h);
    check(hashes.get(hashKey) === h && /^[a-f0-9]{64}$/.test(h), "packet");
    const slot = [Math.floor(turn/12),order,group,k,m,pos].join("/");
    check(!slots.has(slot), "unbalanced"); slots.add(slot);
    const label = [group,k,m].join("/");
    if (order === "ba") check(labels[i-216-pos+11-pos] === label, "reverse");
    labels.push(label);
    const q = [order,turn,group].join("/");
    if (!queues.has(q)) queues.set(q,i-pos);
    check(queues.get(q) === i-pos, "split group");
    const id = [order,k,t,n].join(" ");
    if (!table.has(id)) table.set(id, Array.from({length:48}, () => []));
    const batch = table.get(id)[turn];
    check(batch[mode] === undefined, "duplicate");
    batch[mode] = [+total, +first, +rss];
  }
  check(calls === 217728 && slots.size === 20736 && hashes.size === 54 && table.size === 108, "coverage");
  const pairs = [[1,0],[3,2],[2,0],[3,1]];
  function metrics(rows) {
    const abs = [], ratios = [];
    for (const x of [0,1,2]) {
      for (const m of [0,1]) abs.push(median(rows.map(r => r[m][x])) / (x===2 ? 1 : 1e6));
      if (x !== 1) {
        for (const [a,b] of pairs) ratios.push(median(rows.map(r => r[a][x]/r[b][x])));
      }
    }
    const fail = [];
    for (const [j,v] of ratios.entries()) {
      if (j%4 >= 2 ? (v < 0.9 || v > 1.1) : v > (j<4 ? 0.85 : 1.25)) fail.push(j);
    }
    return {abs,ratios,fail};
  }
  const published = report.trimEnd().split("\n");
  check(published.length === 111 && published[0] === "counts 20736 217728", "report");
  check(published[1] === "client_max child_min " + maxClient + " " + minChild, "memory");
  const fields = published[2].split(" ");
  check(fields.length === 19, "columns");
  const seen = new Set();
  for (const line of published.slice(3)) {
    const row = line.split(" "), id = row.slice(0,4).join(" ");
    check(row.length === 19 && !seen.has(id) && table.has(id), "report key");
    seen.add(id);
    const {abs,ratios,fail} = metrics(table.get(id));
    for (const [j,v] of abs.concat(ratios).entries()) {
      check(Math.abs(v-Number(row[j+4])) <= 0.00000050001, "median " + id);
    }
    check(row[18] === (fail.length ? "0" : "1"), "decision");
  }
  const chunks = ["A","B","C","D","AB","AC","AD","BC","BD","CD","ABC","ABD","ACD","BCD","ABCD"];
  const summary = [], deviations = [], halves = [];
  for (const blocks of chunks) {
    let count = 0, speed = 0, memory = 0;
    for (const [id,rows] of table) {
      if (+id.split(" ")[3] < 8) continue;
      const selected = rows.filter((_,i) => blocks.includes("ABCD"[Math.floor(i/12)]));
      check(selected.length === blocks.length*12, "block");
      const {ratios,fail} = metrics(selected);
      if (!fail.length) count++;
      speed = Math.max(speed,ratios[0],ratios[1]);
      memory = Math.max(memory,ratios[4],ratios[5]);
      for (const j of fail) deviations.push([blocks,id,fields[10+j],ratios[j]]);
      if (blocks === "ABCD") {
        for (let m = 0; m < 4; m++) {
          const values = rows.map(r => r[m][0]);
          halves.push([id,modes[m],median(values.slice(24))/median(values.slice(0,24))]);
        }
      }
    }
    summary.push([blocks,count,speed,memory]);
  }
  return {summary,deviations,halves};
}
function render(records) {
  const values = rows => rows.map(row => row.map(x =>
    typeof x === "number" && !Number.isInteger(x) ? x.toFixed(6) : x
  ).join(" ")).join("\n");
  const halves = [];
  for (const mode of ["fresh","fresh2","pipe","pipe2"]) {
    const v = records.halves.filter(x => x[1] === mode).map(x => x[2]).sort((a,b) => a-b);
    halves.push([mode, v[0], (v[26]+v[27])/2, v[53], v.filter(x => x<0.90 || x>1.10).length]);
  }
  return ["block passed time_max rss_max",values(records.summary),
          "later/earlier min median max outside",values(halves),
          "block order key trace n metric ratio",values(records.deviations)].join("\n");
}
console.log(render(analyze(fs.readFileSync("pipe-results/run.csv","utf8"),
                           fs.readFileSync("pipe-results/report.txt","utf8"))));
JS
```

```text
block passed time_max rss_max
A 40 0.652940 1.180098
B 41 0.611797 1.180189
C 40 0.614802 1.180078
D 43 0.613091 1.180098
AB 50 0.641164 1.180098
AC 52 0.639040 1.180098
AD 50 0.635352 1.180098
BC 53 0.611797 1.180058
BD 50 0.611797 1.180078
CD 50 0.613091 1.180078
ABC 54 0.638484 1.180078
ABD 53 0.632035 1.180098
ACD 53 0.632035 1.180078
BCD 52 0.611797 1.180058
ABCD 54 0.630932 1.180058
later/earlier min median max outside
fresh 0.933023 0.990401 1.116684 2
fresh2 0.889242 0.992936 1.083476 2
pipe 0.807882 1.006128 1.128467 5
pipe2 0.814679 1.005213 1.131216 6
block order key trace n metric ratio
A ab clang short 8 time_pipeAA 1.117049
A ab python mixed 32 time_pipeAA 0.892982
A ab clang short 16 time_pipeAA 0.865557
A ab python short 32 time_pipeAA 1.114944
A ab clang large 8 time_pipeAA 1.121441
A ba python short 8 time_pipeAA 1.219196
A ba gcc short 8 time_pipeAA 1.126473
A ba clang mixed 32 time_pipeAA 1.100106
A ba python mixed 16 time_freshAA 0.899569
A ba python short 16 time_pipeAA 1.113054
A ba clang short 16 time_freshAA 1.102875
A ba clang short 16 time_pipeAA 0.894645
A ba python mixed 8 time_pipeAA 1.109338
A ba gcc short 32 time_pipeAA 1.125161
A ba clang large 8 time_freshAA 1.141639
B ab clang short 8 time_pipeAA 0.885462
B ab python short 8 time_pipeAA 1.128145
B ab clang short 16 time_freshAA 0.891538
B ab clang short 16 time_pipeAA 1.155806
B ab gcc mixed 8 time_pipeAA 1.119011
B ab python mixed 8 time_freshAA 1.154257
B ab clang mixed 8 time_pipeAA 0.863204
B ab clang short 32 time_pipeAA 1.217825
B ab python short 32 time_pipeAA 0.855258
B ba gcc short 8 time_pipeAA 0.806632
B ba clang short 8 time_pipeAA 1.223807
B ba gcc mixed 16 time_pipeAA 0.874595
B ba clang short 16 time_pipeAA 1.242981
B ba clang mixed 8 time_pipeAA 1.170252
C ab gcc short 8 time_pipeAA 0.872518
C ab clang short 8 time_freshAA 1.107943
C ab python short 8 time_freshAA 0.805519
C ab gcc mixed 16 time_pipeAA 1.145636
C ab python mixed 16 time_freshAA 0.893282
C ab python short 16 time_pipeAA 1.160958
C ab clang mixed 8 time_pipeAA 1.115812
C ab gcc short 32 time_freshAA 1.107432
C ab gcc short 32 time_pipeAA 0.855937
C ab gcc large 8 time_pipeAA 1.113213
C ba python short 8 time_pipeAA 0.850368
C ba python mixed 32 time_pipeAA 0.890099
C ba clang large 32 time_freshAA 0.891189
C ba gcc short 16 time_pipeAA 1.120370
C ba clang short 32 time_pipeAA 1.404972
D ab python short 8 time_pipeAA 0.822330
D ab python mixed 32 time_pipeAA 1.108897
D ab python large 32 time_pipeAA 0.882969
D ab gcc short 16 time_pipeAA 1.183948
D ab clang short 16 time_pipeAA 0.865226
D ab clang large 16 time_pipeAA 1.102024
D ab gcc mixed 8 time_freshAA 0.899857
D ab gcc mixed 8 time_pipeAA 1.229736
D ab clang short 32 time_freshAA 1.102094
D ab clang short 32 time_pipeAA 1.125519
D ab gcc short 32 time_pipeAA 0.878431
D ba clang mixed 16 time_pipeAA 0.896381
D ba python short 16 time_pipeAA 0.858211
AB ab python mixed 8 time_freshAA 1.133245
AB ab clang mixed 8 time_pipeAA 0.896974
AB ba clang short 8 time_pipeAA 1.102440
AB ba clang large 8 time_freshAA 1.102987
AC ab gcc mixed 16 time_pipeAA 1.120049
AC ab clang short 16 time_pipeAA 0.885596
AD ab python short 8 time_pipeAA 0.895869
AD ab clang short 16 time_pipeAA 0.865226
AD ab gcc mixed 8 time_pipeAA 1.110209
AD ba clang large 8 time_freshAA 1.102987
BC ab python short 16 time_pipeAA 1.106847
BD ab gcc short 16 time_pipeAA 1.114628
BD ab gcc mixed 8 time_pipeAA 1.145219
BD ab clang short 32 time_pipeAA 1.154854
BD ba clang short 8 time_pipeAA 1.145853
CD ab python short 8 time_freshAA 0.854882
CD ab python short 8 time_pipeAA 0.883173
CD ab clang short 16 time_pipeAA 0.881393
CD ab gcc short 32 time_pipeAA 0.876431
CD ba clang short 32 time_pipeAA 1.115540
ABD ab gcc mixed 8 time_pipeAA 1.119011
ACD ab clang short 16 time_pipeAA 0.877705
BCD ab gcc mixed 8 time_pipeAA 1.103283
BCD ab clang short 32 time_pipeAA 1.101431
```

</details>
