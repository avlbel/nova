"""B4 owner, unchanged expressions and exact observables with three preambles."""
from argparse import ArgumentParser
from array import array
from collections import Counter
from itertools import product
import os
from pathlib import Path
from random import Random
import resource
import signal
import subprocess as sp
import sys
import tempfile

import variant

MAX = 2**64 - 1
LOW = -2**31
ZERO = "zero divisor"
OVERFLOW = "overflow"

SOURCE = """fn rem(x:usize, y:usize)->usize {
    return x % y
}
fn quotient(x:usize, y:usize)->usize {
    return x / y
}
fn signedRem(x:i32, y:i32)->i32 {
    return x % y
}
fn signedDiv(x:i32, y:i32)->i32 {
    return x / y
}
fn nested(x:usize, y:usize, z:usize)->usize {
    return x % (y % z)
}
fn competing(x:usize, y:usize, z:usize)->usize {
    return (x - 1) % (y + z)
}
fn chain(x:usize, y:usize, z:usize)->usize {
    return (x / y) % (x % z)
}
fn one(x:usize)->usize {
    return x % 1
}
fn power(x:usize)->usize {
    return x % 128
}
fn constant(x:usize)->usize {
    return x % 130
}
fn largest(x:usize)->usize {
    return x % 18446744073709551615
}
fn limited(x:usize, limit:usize)->usize {
    let m=limit%65519+2
    return x % m
}
fn literalZero(x:usize)->usize {
    return x % 0
}
fn mark(a:&mut Array<usize>, value:usize, tag:usize)->usize {
    a[0]=a[0]*10+tag
    return value
}
fn effects(a:&mut Array<usize>, x:usize, y:usize)->usize {
    return mark(&mut a,x,1) % mark(&mut a,y,2)
}
fn lazy(a:&mut Array<usize>, x:usize, y:usize, z:usize)->bool {
    return z==0 || mark(&mut a,x,1) % mark(&mut a,y,2)==0
}
fn both(a:&mut Array<usize>, x:usize, y:usize, z:usize)->bool {
    return z>0 && mark(&mut a,x,1) % mark(&mut a,y,2)>0
}
"""

DRIVER = r"""
/* Every operand of interest comes from a record. The two calls to mark
   must leave 12, even when both operands are equal. A skipped RHS leaves 0. */
#if defined(FLOW_WIDE) != EXPECT_WIDE
#error unexpected arithmetic path
#endif

int main(void) {
    size_t r[4];
    while (fread(r, sizeof r, 1, stdin)==1) {
        size_t x=r[1], y=r[2], z=r[3], word=0, value;
        NStack stack={&word,1,1,1};
        Array_0_usize a={{&stack,0,1},1,&word};
        switch (r[0]) {
        case 0: value=fn_rem(x,y); break;
        case 1: value=fn_quotient(x,y); break;
        case 2:
        case 3: {
            int32_t sx=(int64_t)x+INT32_MIN, sy=(int64_t)y+INT32_MIN;
            value=r[0]==2 ? fn_signedRem(sx,sy) : fn_signedDiv(sx,sy);
            break;
        }
        case 4: value=fn_nested(x,y,z); break;
        case 5: value=fn_competing(x,y,z); break;
        case 6: value=fn_chain(x,y,z); break;
        case 7: value=fn_one(x); break;
        case 8: value=fn_power(x); break;
        case 9: value=fn_constant(x); break;
        case 10: value=fn_largest(x); break;
        case 11: value=fn_limited(x,y); break;
        case 12: value=fn_literalZero(x); break;
        case 13: value=fn_effects(&a,x,y); break;
        case 14: value=fn_lazy(&a,x,y,z); break;
        case 15: value=fn_both(&a,x,y,z); break;
        default: return 2;
        }
        if (a.len!=1 || a.data!=&word || a.frame.stack!=&stack || stack.top!=1) return 3;
        size_t result[2]={value,word};
        if (fwrite(result,sizeof result,1,stdout)!=1) return 4;
    }
    return feof(stdin) && !ferror(stdin) ? 0 : 5;
}
"""

def unsigned():
    """Quotient boundaries on both sides of powers of two, plus arbitrary words."""
    divisors = {k for bit in range(65) for k in range(2**bit-2, 2**bit+3) if 0 < k <= MAX}
    for d in sorted(divisors | set(range(1, 257)) | {65519, 65520}):
        last = MAX//d*d
        pivots = (0, d, 2*d, last, last-d, 2**32, 2**63, MAX)
        for x in sorted({p+i for p in pivots for i in (-1, 0, 1) if 0 <= p+i <= MAX}):
            yield x, d
    rng = Random(201790)
    for _ in range(4096):
        yield rng.getrandbits(64), rng.randrange(1, MAX+1)


def cases():
    requests, answers = array("Q"), array("Q")
    failures = {}
    assert requests.itemsize == 8 and sys.byteorder == "little"

    def ok(op, x, y, z, result, trace=0):
        requests.extend((op,x,y,z))
        answers.extend((result & MAX, trace))

    def fail(op, x, y, z, site, reason=ZERO):
        key = op, x, y, z
        assert key not in failures
        failures[key] = (site, reason)

    for x, y in unsigned():
        ok(0, x,y,0, x % y)
        ok(1, x,y,0, x // y)
        ok(13, x,y,0, x % y, 12)

    signed = (LOW, LOW+1, -130, -3, -1, 0, 1, 2, 7, 130, -LOW-1)
    for x, y in product(signed, repeat=2):
        a,b = x-LOW, y-LOW
        if y == 0 or (x,y) == (LOW,-1):
            fail(2, a,b,0, "8:12", ZERO if y==0 else OVERFLOW)
            fail(3, a,b,0, "11:12", ZERO if y==0 else OVERFLOW)
            continue
        q = abs(x)//abs(y)
        if (x < 0) != (y < 0):
            q = -q
        ok(2, a,b,0, x - q*y)
        ok(3, a,b,0, q)

    edges = (0, 1, 2, 127, 128, 129, 130, 131, 65518, 65519, 65520, 2**63, MAX-1, MAX)
    for x in edges:
        for i, d in enumerate((1,128,130,MAX), 7):
            ok(i, x,0,0, x % d)
        for y in edges:
            ok(11, x,y,0, x % (y % 65519 + 2))
            ok(14, x,y,0, True)
            ok(15, x,y,0, False)
            if y:
                ok(14, x,y,1, x % y == 0, 12)
                ok(15, x,y,1, x % y != 0, 12)

    for x,y,z in product(edges, repeat=3):
        if z and y%z:
            ok(4, x,y,z, x % (y % z))
        if x and 0 < y+z <= MAX:
            ok(5, x,y,z, (x-1) % (y+z))
        if y and z and x%z:
            ok(6, x,y,z, (x//y) % (x%z))

    # Locations are in SOURCE, including the opening parenthesis of a left child.
    for x in (0,1,MAX):
        fail(0, x,0,0, "2:12")
        fail(1, x,0,0, "5:12")
        fail(4, x,1,0, "14:17")
        fail(4, x,MAX,MAX, "14:12")
        fail(6, x,0,0, "20:13")
        fail(6, x,1,0, "20:23")
        fail(6, x,1,1, "20:12")
        fail(12, x,0,0, "39:12")
        fail(13, x,0,0, "46:12")
        fail(14, x,0,1, "49:20")
        fail(15, x,0,1, "52:19")
    fail(5, 0,MAX,1, "17:13", OVERFLOW)
    fail(5, 0,0,0, "17:13", OVERFLOW)
    fail(5, 1,MAX,1, "17:23", OVERFLOW)
    fail(5, 1,0,0, "17:12")
    assert len(requests) == 2*len(answers)
    return requests, answers, failures

def build(root, code, cc, path, san):
    exe, obj = root/"probe", root/"probe.o"
    flags = [cc, "-O3", "-march=native"]
    links = []
    if san:
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        links.append("-no-pie")
    defs = ["-DEXPECT_WIDE="+str(int(path=="scale"))]
    if path == "fallback":
        defs.append("-U__SIZEOF_INT128__")
    sp.run([*flags, "-std=c11", *defs, "-x", "c", "-c", "-", "-o", obj],
           input=(code+"\n"+DRIVER).encode(), check=True, timeout=60)
    if san:
        refs = sp.check_output(["nm","-u",obj])
        assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs, refs
    sp.run([*flags, *links, obj, "-o", exe], check=True, timeout=60)
    return exe


def check(exe, requests, answers, failures):
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    p = sp.run([exe], input=requests.tobytes(), capture_output=True, env=env, timeout=30)
    assert p.returncode==0 and not p.stderr, (p.returncode, p.stderr[:512])
    actual = array("Q", p.stdout)
    assert len(actual)==len(answers)
    for i, (x,y) in enumerate(zip(actual, answers)):
        if x != y:
            j = i//2
            raise AssertionError((j, list(requests[4*j:4*j+4]), i%2, x, y))
    for args, (site, reason) in failures.items():
        p = sp.run([exe], input=array("Q",args).tobytes(), capture_output=True, env=env, timeout=10)
        message = f"{site}: Nova trap: {reason}\n".encode()
        assert (p.returncode, p.stdout, p.stderr) == (-signal.SIGABRT,b"",message), (
            args, message, p.returncode, p.stdout, p.stderr[:512])


def audit(kit, san):
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    sp.run(["sha256sum","-c","--quiet","SHA256SUMS"], cwd=kit, check=True)
    source = sp.check_output(["bash",kit/"c11.sh","--diagnostics=json"], input=SOURCE.encode(),
                             timeout=30).decode()
    prefix = (kit/"prefix.h").read_text()
    assert source.startswith(prefix) and len(source)>len(prefix)
    original = variant.recode(source,"native")
    changed = variant.recode(source,"scale")
    assert original==source and changed!=source
    assert changed==variant.recode(prefix,"scale")+source[len(prefix):]
    samples = cases()
    with tempfile.TemporaryDirectory() as work:
        for path, code in (("native",original), ("scale",changed), ("fallback",changed)):
            for cc in ("gcc","clang"):
                exe = build(Path(work), code,cc,path,san)
                check(exe, *samples)
                print(cc,path,"sanitize",san,"returns",len(samples[1])//2,
                      "traps",dict(Counter(reason for _,reason in samples[2].values())), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("kit",type=Path)
    parser.add_argument("--sanitize",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    audit(args.kit.resolve(), args.sanitize)
