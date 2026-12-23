"""Isolated variants of the B4 usize addition guard on LP64, only for this study."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import random
import resource
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import emit_check
import verify as v

BASE = "case '+': if (x <= SIZE_MAX - y) return x + y; break;"
FORMS = {
    "base": BASE,
    "carry": """case '+': {
            size_t sum = x + y;
            if (sum >= x) return sum;
            break;
        }""",
    "builtin": """case '+': {
            size_t sum;
            if (!__builtin_add_overflow(x, y, &sum)) return sum;
            break;
        }""",
}


def preamble(kind):
    if host.PREAMBLE.count(BASE) != 1:
        raise ValueError("review B4 runtime")
    return host.PREAMBLE.replace(BASE, FORMS[kind])


def check(cc, san, count):
    source = """fn add(x:usize,y:usize)->usize{
    return x+y
}
fn guarded(x:usize,y:usize)->bool{
    return x>0 || x+y>0
}"""
    main = """
#include <stdlib.h>
#include <stdio.h>
int main(int argc,char **argv){
    if(argc!=3) return 2;
    size_t x=strtoull(argv[1],0,10),y=strtoull(argv[2],0,10);
    if(fn_guarded(x,y)!=(x!=0 || y!=0))return 3;
    printf("%zu\\n",fn_add(x,y));
}
"""
    values = probe.VALUES["usize"] + [2**63 - 1, 2**63]
    rng = random.Random(3671)
    pairs = list(product(values, repeat=2))
    for _ in range(count):
        x = rng.getrandbits(64)
        pairs.extend([(x, rng.getrandbits(64)), (x, probe.MAX - x)])
        if x:
            pairs.append((x, probe.MAX - x + 1))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        host.build(root / "emit", cc, san, loops=True)
        definitions = emit_check.compile_source(root / "emit", source)
        for kind in ("python", *FORMS):
            code = v.check(source) if kind == "python" else preamble(kind) + definitions
            binary = probe.build(root, cc, code + main, san)
            totals = Counter()
            digest = sha256()
            for x, y in pairs:
                result = probe.observe(binary, [str(x), str(y)])
                answer = (
                    (0, f"{x + y}\n".encode(), b"")
                    if x + y <= probe.MAX
                    else (-signal.SIGABRT, b"", b"2:12: Nova trap: overflow\n")
                )
                assert result == answer, (kind, x, y, answer, result)
                totals[result[0]] += 1
                digest.update(repr((x, y, result)).encode())
            print(
                cc,
                kind,
                "san" if san else "ordinary",
                len(pairs),
                dict(totals),
                digest.hexdigest(),
                flush=True,
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--random", type=int, default=128)
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    check(args.cc, args.sanitize, args.random)
