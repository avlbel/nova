"""Frame the two exports. No agent response is used to generate a task."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parent
TASKS = "ST"
SEED = 201750
RADICES = {"S": (524288,), "T": (262144,524288)}
NUMBERS = ("131072", "262144", "524288", "1048576")
EXPRESSIONS = NUMBERS + tuple("0"+v for v in NUMBERS) + ("(131072 + 131072)",)
CMP = ("<", ">", "==", "!=")
WORDS = ("part", "digit", "step", "batch", "sum", "balance")
ROWS = ("line", "record", "item", "current", "row", "event")


def digest(value):
    return sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def stamp(data):
    return digest(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",",":")))


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=f)


def read_log(path):
    if not path.exists():
        return []
    return [json.loads(row) for row in path.read_text().splitlines()]


def assignments(reserve=False):
    seats = []
    rng = Random(SEED)
    for pair in range(6):
        order = "ST" if pair%2 == 0 else "TS"
        for positions in (True, False):
            seats.append(dict(pair=pair, order=order, positions=positions))
    rng.shuffle(seats)
    return {f"{prefix}{i:02d}": setup for prefix in ("sr" if reserve else "s")
            for i,setup in enumerate(seats)}


@dataclass(frozen=True)
class Slot:
    line: int
    start: int
    atom: str
    valid: tuple
    wanted: str


def template(task, pair):
    """One replaceable expression per selected line. Offsets in Unicode characters."""
    assert task in TASKS and 0 <= pair < 6
    fields = ("shift", "net") if task=="S" else ("start", "end", "fuel", "pay")
    sums = ("net",) if task=="S" else ("fuel", "pay")
    state, row = WORDS[pair], ROWS[pair]
    head = [f"// Ledger revision {pair+1}"] + ["", "// Input records"][:pair%3]
    lines = head + ["struct Entry {"] + ["    "+k+": i32" for k in fields] + ["}", ""]
    lines += ["struct Stats {", "    count: usize"]
    names = [(state+"H"+str(j),state+"L"+str(j)) for j in range(1,len(sums)+1)]
    for j in range(1,len(sums)+1):
        lines += [f"    h{j}: i32",f"    l{j}: i32"]
    lines += ["}", "", "fn work(items: &Array<Entry>) -> Stats {",
              "    var count: usize = 0", "    var i: usize = 0"]
    for a,b in names:
        lines += [f"    var {a}: i32 = 0", f"    var {b}: i32 = 0"]
    lines += ["    while i + 1 < items.len {", f"        let {row} = items[i]"]
    slots = []

    def site(prefix, current, valid, wanted, suffix=""):
        slots.append(Slot(len(lines)+1,len(prefix),current,valid,wanted))
        lines.append(prefix+current+suffix)

    if task=="S":
        site(f"        if {row}.shift ", "==", CMP, "!=", " items[i + 1].shift {")
    else:
        site(f"        if {row}.end ", "<", CMP, "<", " items[i + 1].start {")
    lines.append("            count = count + 1")
    rng = Random(SEED + 100*pair + ord(task))
    for j,((a,b),field) in enumerate(zip(names,sums)):
        wanted = str(RADICES[task][j])
        values = [wanted]*4
        if task=="S":
            values = ["1048576"]*4
            values[(pair+1)%4] = wanted
        elif j==0:
            expr, old = rng.sample(range(4),2)
            values[expr] = "(131072 + 131072)"
            values[old] = "524288"
        else:
            values[(pair+3)%4] = "0"+wanted
        for line,value in zip((f"{a} = {a} + {row}.{field} / ", f"{b} = {b} + {row}.{field} % ",
                               f"{a} = {a} + {b} / ", f"{b} = {b} % "), values):
            site("            "+line,value,EXPRESSIONS,wanted)
    lines += ["        }","        i = i + 1","    }","    return Stats {","        count: count,"]
    for j,(a,b) in enumerate(names,1):
        lines.append(f"        h{j}: {a},")
        suffix = "," if j<len(sums) else ""
        if task=="T":
            site(f"        l{j}: ",names[2-j][1],tuple(n[1] for n in names),b,suffix)
        else:
            lines.append(f"        l{j}: {b}")
    lines += ["    }","}"]
    return lines, slots


def render(lines, slots, changes):
    result = lines.copy()
    for slot in slots:
        if slot.line in changes:
            text = result[slot.line-1]
            end = slot.start+len(slot.atom)
            assert text[slot.start:end] == slot.atom and changes[slot.line] in slot.valid
            result[slot.line-1] = text[:slot.start]+changes[slot.line]+text[end:]
    return "\n".join(result)+"\n"


def draft(task,pair):
    lines, slots = template(task,pair)
    return render(lines,slots,{})


def canonical(task,pair=0):
    lines, slots = template(task,pair)
    return render(lines,slots,{s.line:s.wanted for s in slots})
