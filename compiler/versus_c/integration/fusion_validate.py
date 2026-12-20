"""Cross the public selection flags with partial writes and competing failures."""

from array import array
import subprocess as sp
import sys

from mixed import ROOT
from validate import MODULE, ERRORS, main, driver
from test_irfusion01 import RANGE, FLIGHTS, MULTI

MODES = {
    "base": (),
    "both": ("--opt-ir",),
    "wide": ("--opt-ir", "--no-ir-pack"),
    "lookup": ("--opt-ir", "--ir-fusion", "lookup"),
    "stream": ("--opt-ir", "--ir-fusion", "stream"),
}
for name in ("lookup", "stream"):
    MODES[f"{name}_plain"] = MODES[name] + ("--no-compact",)
    MODES[f"{name}_wide"] = MODES[name] + ("--no-ir-pack",)

BOUNDED = RANGE.replace(
    "fn run(n: usize)", "fn bounded(n: usize, out: &mut Array<usize>)"
).replace("acc = acc", "out[j] = v.x + 7\n        acc = acc")
PROBE = (
    MODULE
    + "\n"
    + BOUNDED
    + "\n"
    + MULTI
    + "\n"
    + FLIGHTS.replace("fn report(", "fn filter(")
)


def generate(path, mode):
    return sp.check_output(
        [
            sys.executable,
            "-S",
            ROOT / "nova01.py",
            "--library",
            "--emit-c",
            *MODES[mode],
            path,
        ],
        text=True,
        timeout=30,
    )


STOPS = {
    **ERRORS,
    "range": "186:29: Nova trap: range int[0..1]",
    "div": "194:15: Nova trap: zero divisor",
    "index": "193:9: Nova trap: index out of range",
    "keys": "205:9: Nova trap: stack capacity",
    "fill": "232:13: Nova trap: stack capacity",
    "hour": "239:31: Nova trap: index out of range",
    "late": "239:31: Nova trap: index out of range",
}


def states(case, bits):
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits and sys.byteorder == "little"
    out = array(kind, [2**bits - 1, 0, 1, 2, 2**bits - 1])
    before = out.tobytes()
    if case == "div":
        out[1] = 7
    if case in ("hour", "late"):
        out[2] += 1000
    if case == "ok":
        out[2] += 8000
    return before, out.tobytes()


def harness(bits):
    probe = """
    int fd=open("state",O_RDWR);
    if(fd<0) return 10;
    size_t *state=mmap(NULL,5*sizeof(size_t),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(state==MAP_FAILED) return 11;
    close(fd);
    Array_0_usize out={.len=3,.data=state+1};
    const char *test=argv[1];
    if(!strcmp(test,"range")){fn_bounded(3,&out);return 12;}
    if(!strcmp(test,"div")){fn_bounded(2,&out);return 13;}
    if(!strcmp(test,"index")){out.len=0;fn_bounded(1,&out);return 14;}
    if(!strcmp(test,"keys")){fn_summary(&e);return 15;}
    S_Flight rows[9], saved[9];
    for(size_t i=0;i<9;i++) rows[i]=(S_Flight){.f_hour=1,.f_miles=1000};
    Array_0_Flight input={.len=9,.data=rows};
    if(!strcmp(test,"fill")||!strcmp(test,"hour")||!strcmp(test,"late")){
        rows[1].f_hour=3;
        if(!strcmp(test,"hour")) input.len=8;
        if(!strcmp(test,"late")) rows[8].f_miles=999;
        fn_filter(&input,&out);
        return 16;
    }
    if(!strcmp(test,"ok")){
        if(fn_bounded(0,&out)!=1)return 17;
        rows[0].f_miles=999;
        memcpy(saved,rows,sizeof(rows));
        fn_filter(&input,&out);
        if(memcmp(rows,saved,sizeof(rows)))return 18;
        size_t hi=0, count=0, hash=0;
        for(e.len=0;e.len<=8;e.len++){
            if(fn_summary(&e)!=hi+count+hash)return 19;
            size_t k=xs[e.len]%251;
            if(k>hi)hi=k;
            count+=k>=100;
            hash=(hash*31+k)%1000003;
        }
    }
    if(munmap(state,5*sizeof(size_t)))return 20;
"""
    code = driver(bits)
    assert code.count("memcpy(copy,xs,sizeof(xs));") == 1
    prefix = "#include <fcntl.h>\n#include <sys/mman.h>\n#include <unistd.h>\n"
    return prefix + code.replace(
        "memcpy(copy,xs,sizeof(xs));", "memcpy(copy,xs,sizeof(xs));" + probe
    )


if __name__ == "__main__":
    main(MODES, generate, module=PROBE, harness=harness, errors=STOPS, states=states)
