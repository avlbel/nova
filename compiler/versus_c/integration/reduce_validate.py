"""Small-capacity ABI checks, with independent prefix state after SIGABRT."""

import argparse
from array import array
import sys

from validate import main
from count_validate import emit
from reduction import lower


TEMPLATE = """fn NAME(n: usize, x: usize, out: &mut Array<usize>) -> usize {
    var values = Array<usize>()
    var i: usize = 0
    while i < n {
        values.push(EXPR)
        i = i + 1
    }
    var total: usize = 0
    var j: usize = 0
    while j < values.len {
        total = total + values[j]
        out[j] = total
        j = j + 1
    }
    return total
}
"""


def module(bits):
    floor = (2**bits - 1) // 8
    return "".join(
        TEMPLATE.replace("NAME", name).replace("EXPR", expr)
        for name, expr in (
            ("below", f"x % {floor + 1}"),
            ("above", f"x % {floor + 2}"),
            ("small", "x % 251"),
            ("stop", "x / i"),
        )
    )


MODES = {
    "base": None,
    "both_count": None,
    "stream_count": None,
    "sum": {},
    "pre": dict(bounded=False, reserve=True),
    "joint": dict(reserve=True),
    "joined_wide": dict(reserve=True, pack=False),
    "fused": dict(stream=True),
    "fused_wide": dict(stream=True, pack=False),
}


def generate(path, mode):
    opts = MODES[mode]
    if opts is None:
        return emit(path, mode)
    text, sites, pre = lower(path.read_text(), **opts)
    names = ["below", "above", "small"]
    assert [n for n, pos, u in sites] == (names if opts.get("bounded", True) else [])
    assert pre == (names if opts.get("reserve") else [])
    return text


ERRORS = {
    "above": "27:17: Nova trap: overflow",
    "full": "21:9: Nova trap: stack capacity",
    "both": "21:9: Nova trap: stack capacity",
    "index": "28:9: Nova trap: index out of range",
    "last": "27:17: Nova trap: overflow",
    "short": "44:9: Nova trap: index out of range",
    "stop": "53:21: Nova trap: zero divisor",
}


def states(case, bits):
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits and sys.byteorder == "little"
    maximum = 2**bits - 1
    words = array(kind, [maximum] * 10)
    before = words.tobytes()
    count = {"above": 7, "last": 7, "index": 1, "short": 2, "ok": 8}.get(case, 0)
    value = {"ok": maximum // 8, "short": 250}.get(case, maximum // 8 + 1)
    for i in range(count):
        words[i + 1] = (i + 1) * value
    return before, words.tobytes()


def harness(bits):
    return (
        f'_Static_assert(sizeof(size_t)*8=={bits},"word");\n'
        + """
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
int main(int argc, char **argv){
    if(argc!=2) return 1;
    int fd=open("state",O_RDWR);
    if(fd<0) return 2;
    size_t *data=mmap(NULL,10*sizeof(size_t),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(data==MAP_FAILED) return 3;
    close(fd);
    Array_0_usize out={.len=8,.data=data+1};
    const char *test=argv[1];
    size_t u=SIZE_MAX/8;
    if(!strcmp(test,"ok")){
        for(size_t n=0;n<=8;n++){
            if(fn_small(n,250,&out)!=n*250) return 4;
            if(fn_above(n,u,&out)!=n*u) return 5;
            if(fn_below(n,u,&out)!=n*u) return 6;
        }
        return munmap(data,10*sizeof(size_t))!=0;
    }
    if(!strcmp(test,"stop")) fn_stop(9,u,&out);
    if(!strcmp(test,"short")) {out.len=2;fn_small(8,250,&out);}
    if(!strcmp(test,"both")) out.len=0;
    if(!strcmp(test,"index")) out.len=1;
    if(!strcmp(test,"last")) out.len=7;
    size_t n=(!strcmp(test,"both")||!strcmp(test,"full")) ? 9 : 8;
    fn_above(n,u+1,&out);
    return 7;
}
"""
    )


def validate(modes=MODES, generator=generate):
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--bits", type=int, default=64)
    args, _ = p.parse_known_args()
    main(
        modes,
        generator,
        module=module(args.bits),
        harness=harness,
        errors=ERRORS,
        states=states,
    )


if __name__ == "__main__":
    validate()
