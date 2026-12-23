"""Cross-check proof, emitted checks, all outputs on A and the first trap."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import os
import random
import resource
import signal
import struct
import subprocess as sp
import sys
import tempfile

import emit
from llvm_backend01.driver import write_object
from proof import shrinking

NATIVE = emit.COMP / "trials" / "replacements" / "native"
sys.path.insert(0, str(NATIVE))
import matrix  # noqa: E402

MAX = 2**64 - 1
FLAGS = [
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
    "-fno-omit-frame-pointer",
    "-no-pie",
]
ENTRY = """#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
extern size_t fn_apply(size_t,size_t,bool);
int main(int argc,char **argv){
    if(argc==4) {
        printf("%zu\\n",fn_apply(strtoull(argv[1],0,10),strtoull(argv[2],0,10),atoi(argv[3])));
        return 0;
    }
    size_t x[3];
    while(fread(x,sizeof x,1,stdin)==1) {
        size_t y=fn_apply(x[0],x[1],x[2]);
        if(fwrite(&y,sizeof y,1,stdout)!=1) abort();
    }
    return ferror(stdin)||fflush(stdout);
}
"""


def text(
    div=3,
    mod=5,
    increment=7,
    initial=11,
    cond="r != 0",
    before="",
    after="",
    tail="",
    flip=False,
    change="",
):
    step = f"word=word/{div}"
    if change:
        step = change
    return f"""fn apply(value:usize,count:usize,flag:bool)->usize{{
    var word=value
    var acc:usize={initial}
    var j:usize=0
    while j<count {{
        let r=word%{mod}
        {step if flip else ""}
        {before}
        if {cond} {{
            if flag {{acc=acc+{increment}}} else {{acc=acc+1}}
        }}
        {after}
        j=j+1
        {"" if flip else step}
    }}
    {tail}
    return acc
}}"""


def rejected():
    yield text(div=1)
    yield text(div=0)
    yield text(mod=0)
    yield text(div="count")
    yield text(cond="r>=0")
    yield text(cond="r==0")
    yield text(cond="r!=2")
    yield text(cond="r<2")
    yield text(cond="flag")
    yield text(initial=MAX)
    yield text(initial=2**32 - 512)
    yield text(increment=2**26)
    yield text(before="word=value")
    yield text(after="word=word/3")
    yield text(tail="word=1")
    yield text(tail="acc=acc+1")
    yield text(after="acc=acc+1")
    yield text(before="acc=count")
    yield text(before="if flag { continue }")
    yield text(before="while j<word{j=j+1}")
    yield text(change="if flag {word=word/3}")
    yield text(change="word=value/3")
    yield text(change="word=word*3")
    yield text(change="word=count/2")
    yield text(before="if flag { break }")
    yield text().replace("let r", "var r")
    yield text().replace("let r=word%5", "let r=value%5")
    yield text().replace("acc=acc+1", "acc=1+acc")
    yield text(after="j=copy(j)") + "\nfn copy(x:usize)->usize{return x}"
    yield text(before="let other=&word")
    yield (
        text()
        .replace("let r=word%5", "")
        .replace("while j<count", "let r=word%5\nwhile j<count")
    )


def checks(src, count):
    info = {}
    for path in (emit.c11, emit.llvm):
        a, b, proofs = path(src)
        places = proofs["apply"]
        assert len(places) == count, (src, places)
        if path is emit.c11:
            assert a.count(',"overflow",') - b.count(',"overflow",') == count
        else:
            assert b.count("add nuw") - a.count("add nuw") == count
            assert (
                a.count("call {i64, i1} @llvm.uadd")
                - b.count("call {i64, i1} @llvm.uadd")
                == count
            )
        if not count:
            assert a == b
        info[path.__name__] = a, b
    return info


def structural():
    rejected_count = 0
    for s in rejected():
        # A borrow is legal outside the scalar LLVM subset. The proof
        # itself must decline it before trying a target-specific emitter.
        if "&word" in s:
            _, g = emit.ir01.optimize(s)
            assert not shrinking(g["apply"])
        else:
            checks(s, 0)
        rejected_count += 1
    for s in [
        text(),
        text(flip=True),
        text(initial=2**32 - 513),
        text(cond="r>=1"),
        text(cond="r==4"),
        text().replace("acc", "score").replace("word", "cursor"),
    ]:
        checks(s, 2)
    print("accepted", 6, "rejected", rejected_count, flush=True)


def compile_one(folder, src, cc, llvm=False, san=False):
    obj = folder / "work.o"
    exe = folder / "app"
    flags = ["-O2"]
    if san:
        flags.extend(FLAGS)
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    if llvm:
        write_object(src, obj)
    else:
        obj = folder / "work.c"
        obj.write_text(src)
    (folder / "host.c").write_text(ENTRY)
    sp.run(
        [cc, "-std=c11", *flags, obj, folder / "host.c", "-o", exe],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return exe


def apps(folder, src, n, san, checker=checks):
    pair = checker(src, n)
    for cc in ("gcc", "clang"):
        for code in pair["c11"]:
            yield compile_one(folder, code, cc, san=san)
    if not san:
        for code in pair["llvm"]:
            yield compile_one(folder, code, "gcc", llvm=True)


def execute(folder, src, count, tests, expected, san, checker=checks):
    for exe in apps(folder, src, count, san, checker):
        proc = sp.run([exe], input=tests, capture_output=True, timeout=20)
        assert not proc.returncode and not proc.stderr and proc.stdout == expected, (
            proc.returncode,
            proc.stderr[:200],
        )


def all_a(folder, san, checker=checks):
    raw = bytearray()
    for n in range(6):
        for x in range(8**n):
            for flag in range(2):
                raw.extend(struct.pack("<3Q", x, n, flag))
    expected = b"".join(struct.pack("<Q", v) for v in matrix.judge.expected("A"))
    docs = matrix.inputs()
    for name in matrix.SOURCES:
        execute(folder, docs["A", name], 2, raw, expected, san, checker)
    print("A", len(docs) // 4, len(raw) // 24, sha256(expected).hexdigest(), flush=True)


def extra(folder, rng, count, san, checker=checks):
    words = {
        0,
        1,
        MAX,
        MAX - 1,
        *((1 << k) + d for k in range(1, 64) for d in (-1, 0, 1)),
    }
    rows = [
        (w, n, f)
        for w in sorted(words)
        for n in [0, 1, 2, 31, 32, 63, 64, 65, 129]
        for f in [0, 1]
    ]
    rows.extend(
        (rng.getrandbits(64), rng.randrange(150), rng.randrange(2)) for _ in range(1000)
    )
    tests = b"".join(struct.pack("<3Q", *row) for row in rows)
    digest = sha256()
    for i in range(count):
        d = rng.choice([2, 3, 7, 8, 13, 16, 64, MAX])
        m = rng.choice([1, 2, 4, 5, 7, 13, MAX])
        a = rng.choice([1, 2, 5, 999, 325522])
        start = rng.choice([0, 4, 31, 2**32 - 1 - 64 * (a + 1)])
        c = rng.choice(["r!=0", "r>0", "r>=1", "r==3"])
        s = text(div=d, mod=m, increment=a, initial=start, cond=c, flip=bool(i % 2))
        expected = bytearray()
        for word, n, f in rows:
            val = start
            for _ in range(n):
                if not word:
                    break
                r = word % m
                if r == 3 if c == "r==3" else r != 0:
                    val += a if f else 1
                word //= d
            expected.extend(struct.pack("<Q", val))
        digest.update(s.encode())
        digest.update(expected)
        execute(folder, s, 2, tests, expected, san, checker)
    print("extra", count, len(rows), digest.hexdigest(), flush=True)


def traps(folder, san, checker=checks):
    for s, n, x, why in [
        (text(initial=MAX), 0, 1, "overflow"),
        (text(div=0), 0, 1, "zero divisor"),
        (text(before="acc=acc-12", tail="j=j/0"), 2, 1, "overflow"),
        (text(before="j=j/0", after="acc=acc-99"), 2, 1, "zero divisor"),
        (text(after="acc=acc-99"), 2, 0, "overflow"),
    ]:
        first = None
        for exe in apps(folder, s, n, san, checker):
            r = sp.run([exe, str(x), "3", "1"], capture_output=True, timeout=4)
            assert (
                r.returncode == -signal.SIGABRT
                and not r.stdout
                and why.encode() in r.stderr
            ), (s, r.returncode, r.stdout, r.stderr)
            if first is None:
                first = r.stderr
            assert r.stderr == first
        print("trap", first.decode().strip(), flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=10)
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    structural()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        traps(root, args.sanitize)
        all_a(root, args.sanitize)
        extra(root, random.Random(2841), args.random, args.sanitize)
