"""The broken expression is legal only before the migration to exclusive loans."""
from random import Random

from common import TASKS, SEED

FAILED = {"E": (1, 3, 6), "R": (0, 2, 4, 7)}
ALIASES = ("acc", "state", "buf", "mem", "carry", "last", "slot", "reg")

PROGRAM = """// Поток {task}, коэффициент {k}.
fn put{j}(out:&mut Array<usize>, i:usize, v:usize)->usize {{
    out[i]=v
    return i+1
}}
fn step{j}(a:&mut Array<usize>, old:usize, word:usize, p:usize, m:usize)->usize {{
    let x=word%m
    a[0]=(old+x+p)%m
    return {result}
}}
fn mix{j}({args}cur:usize, m:usize)->usize {{
    return ({sum})%m
}}
fn {prefix}{j}(xs:&Array<usize>, dst:&mut Array<usize>, limit:usize)->usize {{
    let m=limit%65519+2
    var {s}=Array<usize>()
    {s}.push(0)
    var i:usize=0
    if xs.len>0 && dst.len>0 {{
        dst[0]=xs[0]%m
        i=1
    }}
    while i<xs.len && i<dst.len {{
        {block}
    }}
    return i
}}
"""


def assignments():
    rng = Random(SEED)
    seats = []
    for pair in range(6):
        keys = {task: rng.sample(range(8), 8) for task in TASKS}
        for excerpt in (False, True):
            seats.append(dict(pair=pair, order="RE" if pair%2 else "ER", excerpt=excerpt, keys=keys))
    rng.shuffle(seats)
    return {f"s{i:02d}": seat for i, seat in enumerate(seats)}


def state(task, j):
    return ALIASES[j if task == "E" else 7-j]


def expression(task, j, prev=None, before=None, after=None):
    s = state(task, j)
    old, cur = before or f"{s}[0]", after or f"{s}[0]"
    prefix = "" if task == "E" else old+","
    arg = prev or "dst[i-1]"
    step = f"step{j}(&mut {s},{old},xs[i],{arg},m)"
    return f"i=put{j}(&mut dst,i,mix{j}({prefix}{step},{cur},m))"


def reference(task, j):
    return [f"let old={state(task,j)}[0]", "let p=dst[i-1]", expression(task, j, "p", "old")]


def render(task, j, lines):
    e = task == "E"
    k = j+2
    return PROGRAM.format(task=task, j=j, k=k, s=state(task,j), result="old" if e else "x",
                          args="old:usize, " if e else "old:usize, x:usize, ",
                          sum=f"old+cur*{k}" if e else f"old*{k}+x+cur",
                          prefix="edge" if e else "run", block="\n        ".join(lines))


def blocks(task, correct=False):
    return [reference(task, j) if correct or j not in FAILED[task]
            else [expression(task, j)] for j in range(8)]


def complete(task, changes):
    return [render(task, j, lines) for j, lines in enumerate(changes)]


def correct(task):
    return complete(task, blocks(task, True))
