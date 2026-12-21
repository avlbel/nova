"""Observe lane availability, actual frame entries and the first failure."""

import reduce_validate
import view_validate
from ir_check import emit
from frame_probe import lower
from test_irreduce01 import SENSOR

MODES = ("base", "fused", "probe", "ready", "probe_wide", "ready_wide")
MODULE = SENSOR + "\n" + SENSOR.replace("calibrate", "other")
ERRORS = {
    "busy": "2:5: Nova trap: no free data stack",
    "full": "6:9: Nova trap: stack capacity",
    "warm": "6:9: Nova trap: stack capacity",
    "offset": "6:9: Nova trap: stack capacity",
}


def generate(path, mode):
    if mode in ("base", "fused"):
        return emit(path, mode)
    text = path.read_text()
    code, changed = lower(text, mode.split("_")[0], pack=not mode.endswith("_wide"))
    if text == MODULE:
        assert changed == ["calibrate", "other"]
    elif text == view_validate.MODULE:
        assert changed == ["summary", "transfer"]
    else:
        assert changed == ["below", "above", "small"], changed
    return code


def observe(code, mode, static):
    # Test-only entry counts. Failure injection is on the exact mmap call.
    for old, new in (
        ("if (s->data) return;", "if (s->data) return; ++cold;"),
        ("return (NFrame){s,", "++entered; return (NFrame){s,"),
        ("--f->stack->depth;", "++closed; --f->stack->depth;"),
        ("backing = mmap(", "backing = fail ? MAP_FAILED : mmap("),
    ):
        assert code.count(old) == 1
        code = code.replace(old, new)
    prefix = "#define NOVA_STATIC_STACKS\n" if static else ""
    lane = (
        "Array_0_usize"
        if mode == "base" or mode.endswith("_wide")
        else "Narrow16_usize"
    )
    return (
        prefix
        + "static int cold,entered,closed,fail;\n"
        + code
        + f"\n#define LANES lanes_{lane}\n#define NORMAL {int(mode in ('base', 'fused', 'direct'))}\n"
        f"#define READY {int(mode.startswith(('ready', 'split')))}\n"
    )


def harness(bits):
    return (
        f'_Static_assert(sizeof(size_t)*8=={bits},"word");\n'
        + r"""
_Static_assert(sizeof(LANES)/sizeof(NStack)==2,"two lanes");
int main(int argc,char **argv){
    if(argc!=2) return 1;
    const char *test=argv[1];
    size_t input[]={0,564,565,SIZE_MAX,1,1009,18,900,0};
    Array_0_usize src={.data=NULL,.len=0};
    NStack *a=LANES,*b=LANES+1;
    if(!strcmp(test,"busy")){
        a->depth=b->depth=1;
        fail=1;
        fn_calibrate(&src);
        return 2;
    }
    if(!strcmp(test,"reservation")){
        fail=1;
        fn_calibrate(&src);
        return 3;
    }
    if(!strcmp(test,"full")){
        src.len=9; src.data=input; fn_calibrate(&src);
        return 4;
    }
    if(fn_calibrate(&src) || cold!=1 || !a->data || a->capacity!=8 ||
       entered!=NORMAL+READY || entered!=closed || a->depth || a->top) return 5;
    src.len=8; src.data=input;
    if(!strcmp(test,"offset")){
        a->top=1; fn_calibrate(&src);
        return 6;
    }
    if(!strcmp(test,"warm")){
        src.len=9; fn_calibrate(&src);
        return 7;
    }
    size_t score=0;
    for(size_t i=0;i<8;i++){
        size_t k=3*(input[i]%1009)+7;
        score+=k+(k>1700);
    }
    if(fn_calibrate(&src)!=score || entered!=2*NORMAL+READY ||
       cold!=1 || entered!=closed || a->depth || a->top) return 8;
    a->depth=1; a->top=3;
    void *saved=a->data;
    if(fn_calibrate(&src)!=score || a->data!=saved || a->top!=3 ||
       a->depth!=1 || cold!=2 || !b->data || b->top || b->depth ||
       entered!=3*NORMAL+2*READY || entered!=closed) return 9;
    a->depth=a->top=0; fail=1;
    if(fn_calibrate(&src)!=score || cold!=2 || a->top || a->depth ||
       entered!=4*NORMAL+2*READY || entered!=closed) return 10;
    return 0;
}
"""
    )


def validate(modes=MODES, generator=generate):
    reduce_validate.validate(modes, generator)
    view_validate.main(
        modes,
        generator,
        module=view_validate.MODULE,
        harness=view_validate.harness,
        errors=view_validate.ERRORS,
    )
    for static in (False, True):
        errors = dict(ERRORS)
        if not static:
            errors["reservation"] = "2:5: Nova trap: stack reservation failed"
        view_validate.main(
            modes,
            lambda path, m: observe(generator(path, m), m, static),
            module=MODULE,
            harness=harness,
            errors=errors,
        )


if __name__ == "__main__":
    validate()
