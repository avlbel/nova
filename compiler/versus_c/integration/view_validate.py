"""Direct calls with a borrowed input, including a null data pointer at length zero."""

from reduce_validate import main, emit, lower
from keys import SIMPLE

MODULE = (
    SIMPLE + "\n" + SIMPLE.replace("fn summary(", "fn transfer(").replace("251", "4096")
)
MODES = {
    "base": None,
    "both_count": None,
    "stream_count": None,
    "joint": dict(reserve=True),
    "view": dict(reserve=True, snapshot=True),
    "view_wide": dict(reserve=True, snapshot=True, pack=False),
    "fused": dict(stream=True),
}


def generate(path, mode):
    if MODES[mode] is None:
        return emit(path, mode)
    code, sites, pre = lower(path.read_text(), **MODES[mode])
    assert [u for k, p, u in sites] == [250, 4095]
    assert len(pre) == (0 if mode == "fused" else 2)
    assert code.count("nova_input=") == (2 if mode.startswith("view") else 0)
    return code


def harness(bits):
    return (
        f'_Static_assert(sizeof(size_t)*8=={bits},"word");\n'
        + """
int main(int argc, char **argv){
    if(argc!=2) return 1;
    size_t input[]={0,99,100,SIZE_MAX,251,4095,4096,SIZE_MAX-1,17};
    size_t copy[9];
    memcpy(copy,input,sizeof(input));
    Array_0_usize src={.len=0,.data=NULL};
    if(fn_summary(&src)||fn_transfer(&src))return 2;
    src.len=9;src.data=input;
    if(!strcmp(argv[1],"small")){fn_summary(&src);return 3;}
    if(!strcmp(argv[1],"large")){fn_transfer(&src);return 4;}
    for(size_t start=0;start<9;++start){
        for(size_t d=251;d<=4096;d+=3845){
            size_t hi=0,sum=0,count=0;
            src.data=input+start;
            for(size_t n=0;n<=8 && n+start<=9;++n){
                src.len=n;
                size_t result=d==251?fn_summary(&src):fn_transfer(&src);
                if(result!=hi+sum+count || src.data!=input+start || src.len!=n)return 5;
                if(n+start==9)break;
                size_t k=input[start+n]%d;
                if(hi<k)hi=k;
                sum+=k;count+=k>=100;
            }
        }
    }
    return memcmp(input,copy,sizeof(input))!=0;
}
"""
    )


ERRORS = {
    "small": "6:9: Nova trap: stack capacity",
    "large": f"{SIMPLE.count(chr(10)) + 7}:9: Nova trap: stack capacity",
}


if __name__ == "__main__":
    main(MODES, generate, module=MODULE, harness=harness, errors=ERRORS)
