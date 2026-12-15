"""Cross-check specialized code with checked Nova outside timed runs."""

import os
from bench import Path, sp, tempfile, intervals, variants, indices
from scratch import Compiler, source
from extra import specialize


def verify(tmp, code):
    exe = tmp / "verify"
    sp.run(
        [
            "cc",
            "-O2",
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
            "-x",
            "c",
            "-",
            "-o",
            exe,
        ],
        input=code,
        text=True,
        check=True,
    )
    sp.run([exe], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"), check=True)


with tempfile.TemporaryDirectory() as name:
    tmp = Path(name)
    base = Compiler(source("nova", False), opt_ranges=False).build(True)
    prefix, fn = base.split("size_t fn_run(")
    for mask in range(1, 8):
        code = specialize(base, mask)
        verify(
            tmp,
            code
            + "\nsize_t reference("
            + fn
            + """
int main(void){
    for(size_t w=0;w<=128;w++)
        for(size_t n=0;n<32;n++)
            if(fn_run(n,10000,w)!=reference(n,10000,w)) return 1;
    return fn_run(200000,10000,128)!=reference(200000,10000,128);
}
""",
        )
        print("mask", mask, "ok", flush=True)
    cases = variants(intervals.build("cache", "nova"))
    cases["indices"] = indices(cases["presence"])
    for mode, c in cases.items():
        verify(
            tmp,
            c
            + """
int main(void){
    size_t sizes[]={1,2,7,31,16384,32768,32769};
    for(size_t j=0;j<7;j++){
        size_t w=sizes[j];
        if(fn_run(2000000,9123,w)!=slow_run(2000000,9123,w)) return 1;
    }
}
""",
        )
        print(mode, "ok", flush=True)
