"""Direct ABI test for transferred counts, filter refusal and first stops."""

import subprocess as sp
import sys

from fusion_validate import MODES, PROBE, STOPS, ROOT, harness, states, main
from test_ircount01 import TALLY, FILTER, SIMPLE

OPTIONS = {k: MODES[k] for k in ("base", "both", "stream")}
for key in ("both", "stream", "stream_wide", "stream_plain"):
    OPTIONS[key + "_count"] = MODES[key] + ("--ir-count",)
MODULE = "\n".join(
    [
        PROBE,
        TALLY,
        FILTER.replace("fn tally(", "fn filtered("),
        SIMPLE.replace("fn summary(", "fn conflict(").replace(
            "hash + keys[j]", "hash / (keys[j] - 100)"
        ),
    ]
)


def emit(path, mode):
    return sp.check_output(
        [
            sys.executable,
            "-S",
            ROOT / "nova01.py",
            "--library",
            "--emit-c",
            *OPTIONS[mode],
            path,
        ],
        text=True,
        timeout=30,
    )


ERRORS = {
    **STOPS,
    "tally": "248:9: Nova trap: stack capacity",
    "filter_full": "266:20: Nova trap: stack capacity",
    "limit": "285:9: Nova trap: stack capacity",
    "divide": "295:16: Nova trap: zero divisor",
}


def driver(bits):
    code = harness(bits)
    entry = "const char *test=argv[1];"
    assert code.count(entry) == 1
    return code.replace(
        entry,
        entry
        + """
    int32_t raw[]={INT32_MIN,1,0,INT32_MAX,-1,2,-2,0,3,-4},copyraw[10];
    memcpy(copyraw,raw,sizeof(raw));
    Array_0_i32 v={.len=9,.data=raw};
    if(!strcmp(test,"tally")){fn_tally(&v,0);return 21;}
    if(!strcmp(test,"filter_full")){v.len=10;fn_filtered(&v,0);return 22;}
    if(!strcmp(test,"limit")||!strcmp(test,"divide")){
        for(size_t i=0;i<9;i++) xs[i]=100;
        e.len=!strcmp(test,"limit")?9:8;
        fn_conflict(&e);return 23;
    }
    if(!strcmp(test,"ok")){
        for(v.len=0;v.len<=9;v.len++){
            for(int32_t floor=-5;floor<=5;floor++){
                size_t full=0,partial=0;
                for(size_t i=0;i<v.len;i++) if(raw[i]<floor){
                    full+=1+(i>1);
                    if(i>0) partial+=1+(i>2);
                }
                if(v.len<=8 && fn_tally(&v,floor)!=full)return 24;
                if(fn_filtered(&v,floor)!=partial)return 25;
            }
        }
        if(memcmp(copyraw,raw,sizeof(raw)))return 26;
    }
""",
    )


if __name__ == "__main__":
    main(OPTIONS, emit, module=MODULE, harness=driver, errors=ERRORS, states=states)
