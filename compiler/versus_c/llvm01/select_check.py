"""Audit guarded forwarding against the full IR backend, including capacity-first errors."""

import argparse
from collections import Counter
import os
from pathlib import Path
from random import Random
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory

from select_trial import generate, ir01
from journal_build import HERE, SAN, command

WIDE = (HERE / "selected.nova").read_text()
SUM = (
    WIDE.split("struct Stats")[0]
    + """fn work(items: &Array<Item>) -> i32 {
    var selected = Array<Item>()
    var i: usize = 0
    while i + 1 < items.len {
        let row = items[i]
        if row.id > items[i + 1].id {
            selected.push(row)
        }
        i = i + 1
    }
    var j: usize = 0
    var acc: i32 = 0
    while j < selected.len {
        let x = selected[j]
        acc = acc + x.stock
        j = j + 1
    }
    return acc
}
"""
)
DIV = SUM.replace("acc + x.stock", "acc / x.stock")
LOW, HIGH = -(1 << 31), (1 << 31) - 1


def baseline(text):
    return ir01.optimize(text, compact=True)[0].build(True)


def mutations():
    for old, new in (
        ("i + 1 < items.len", "i < items.len"),
        ("i + 1 < items.len", "i + 2 < items.len"),
        ("items[i + 1]", "items[i + 2]"),
        ("items[i]", "items[0]"),
        ("i = i + 1", "i = i + 2"),
        ("var i: usize = 0", "var i: usize = 1"),
        ("items: &Array", "items: &mut Array"),
        ("row.id >", "row.id + 1 >"),
        ("selected.push(row)", "selected.push(items[i + 1])"),
        ("selected.push(row)", "selected.push(row)\n            selected.push(row)"),
        ("        }\n        i =", "        } else { return 1 }\n        i ="),
        ("j < selected.len", "j < items.len"),
        ("selected[j]", "selected[j + 1]"),
        ("x.stock", "selected[0].stock"),
        ("x.stock", "items[i].id"),
        ("j = j + 1", "j = j + 2"),
        ("var acc: i32 = 0", "var acc: i32 = items[0].id"),
        ("return acc", "return selected[0].stock"),
        ("acc = acc +", "if acc > 0 { break }\n        acc = acc +"),
        ("acc = acc +", "selected[j] = x\n        acc = acc +"),
        ("acc = acc +", "selected.truncate(0)\n        acc = acc +"),
        ("acc = acc +", "i = j\n        acc = acc +"),
        ("x.stock", "external(x.stock)"),
    ):
        assert old in SUM
        text = SUM.replace(old, new)
        if "external" in text:
            text += "fn external(y: i32) -> i32 { return y }\n"
        yield text


def audit(emit):
    for text in mutations():
        code, trace = emit(text)
        assert not trace["work"]["fused"] and code == baseline(text), text
    for op in (">", "<", "==", "!="):
        for a in ("id", "stock"):
            for b in ("id", "stock"):
                text = SUM.replace(
                    "row.id > items[i + 1].id", f"row.{a} {op} items[i + 1].{b}"
                )
                for src in (
                    text,
                    text.replace("selected", "saved").replace("stock", "delta"),
                ):
                    assert emit(src)[1]["work"]["fused"]
    print("rejected", len(list(mutations())), "selected", 32)


def cases():
    rng = Random(2015210)
    for n in range(13):
        for x in (0, 1, LOW, HIGH, -7):
            yield [(n - i, x) for i in range(n)]
        yield [(i, i) for i in range(n)]
        for _ in range(5):
            yield [
                (rng.randrange(-5, 5), rng.choice((LOW, HIGH, -1, 0, 1, 5)))
                for _ in range(n)
            ]
    yield [(5, HIGH), (4, 1), (3, -1), (2, 0), (1, 0)]


def site(src, part):
    return next(
        f"{i}:{row.index(part) + 1}"
        for i, row in enumerate(src.splitlines(), 1)
        if part in row
    )


def model(src, rows, cap, blocked):
    if blocked:
        return site(src, "var selected") + ": Nova trap: no free data stack"
    kept = [value for (x, value), (y, _) in zip(rows, rows[1:]) if x > y]
    if len(kept) > cap:
        return site(src, "selected.push") + ": Nova trap: stack capacity"
    acc = 0
    for v in kept:
        if src == DIV:
            if not v:
                return site(src, "acc /") + ": Nova trap: zero divisor"
        else:
            acc += v
            if not LOW <= acc <= HIGH:
                return site(src, "acc +") + ": Nova trap: overflow"
    return acc


HOST = r"""
#include <assert.h>
#include <string.h>
int main(int argc, char **argv) {
    (void)argv;
    S_Item p[16], before[16];
    size_t n=fread(p,sizeof(S_Item),16,stdin);
    memcpy(before,p,n*sizeof(S_Item));
    NStack *lane=&lanes_Array_0_Item[0];
    if(argc>1) lane->depth=1;
    NStack st={p,n,1,16};
    Array_0_Item a={{&st,0,1},n,p};
    for (int rep=0;rep<3;++rep){
        int32_t result=fn_work(&a);
        assert(a.len==n && a.data==p && a.frame.stack==&st);
        assert(a.frame.mark==0 && a.frame.level==1);
        assert(st.top==n && st.depth==1 && st.capacity==16 && st.data==p);
        assert(lane->depth==0 && lane->top==0 && !memcmp(before,p,n*sizeof(S_Item)));
        if (!rep) printf("%d\n",result);
    }
}
"""


def exercise(tmp, src, code, cc, cap, sanitize):
    extra = []
    if sanitize:
        extra = [*SAN, "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            extra += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    if cap == 1:
        extra.append("-DNOVA_STATIC_STACKS")
    (tmp / "test.c").write_text(code + HOST)
    command(
        tmp, cc, "-std=c11", "-O2", *extra, f"-DNOVA_CAP={cap}", "test.c", "-o", "run"
    )
    counts = Counter()
    for rows in cases():
        block = not rows
        for blocked in [False, True] if block else [False]:
            answer = model(src, rows, cap, blocked)
            result = sp.run(
                [tmp / "run"] + (["blocked"] if blocked else []),
                input=b"".join(pack("<ii", *row) for row in rows),
                capture_output=True,
                timeout=5,
            )
            if isinstance(answer, str):
                assert (result.returncode, result.stdout, result.stderr) == (
                    -signal.SIGABRT,
                    b"",
                    (answer + "\n").encode(),
                ), (answer, result)
                counts[answer.split(": Nova trap: ")[-1]] += 1
            else:
                assert (result.returncode, result.stdout, result.stderr) == (
                    0,
                    f"{answer}\n".encode(),
                    b"",
                ), (answer, result)
                counts["ok"] += 1
    return counts


def verify(tmp, emit, sanitize):
    audit(emit)
    counts = Counter()
    for src in (SUM, DIV):
        candidate, trace = emit(src)
        assert trace["work"]["fused"]
        for cc in ("gcc", "clang"):
            for cap in (1, 7):
                reference = exercise(tmp, src, baseline(src), cc, cap, sanitize)
                actual = exercise(tmp, src, candidate, cc, cap, sanitize)
                assert actual == reference
                counts.update(actual)
    print("per backend", counts, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    with TemporaryDirectory() as t:
        verify(Path(t), generate, parser.parse_args().sanitize)
