"""Exercise true word widths and trap priority through the public compiler."""

import argparse
from collections import Counter
import os
from pathlib import Path
import runpy
from shlex import split
import signal
import subprocess as sp
import tempfile

from mixed import MODES, ROOT, SOURCE, emit, model
from test_compact01 import LOOP

QUEUE = (
    (ROOT / "queue/entity/access/bind1.nova")
    .read_text()
    .replace("fn run(", "fn queue(")
)
MODULE = SOURCE + "\n" + QUEUE + "\n" + LOOP
jobs = runpy.run_path(ROOT / "queue/oracle.py")["model"]
ERRORS = {
    "slot": "43:12: Nova trap: overflow",
    "sum": "61:19: Nova trap: overflow",
    "both": "55:13: Nova trap: stack capacity",
}


def driver(bits):
    top = 2**bits - 1
    events = [top, 0, 64, 65, top - 1, 1, 130, 33, 2]
    sums = [sum(x % 65 * 3 + 1 for x in events[:n]) for n in range(9)]
    result = [
        f'_Static_assert(sizeof(size_t)*8=={bits}, "ABI");',
        "int main(int argc,char **argv){",
        "if(argc!=2) return 1;",
        "size_t xs[]={"
        + ",".join(f"UINT64_C({x})" for x in events)
        + "},weights[194];",
        "size_t sums[]={" + ",".join(map(str, sums)) + "},copy[9];",
        "Array_0_usize e={.len=9,.data=xs},w={.len=194,.data=weights};",
        "memcpy(copy,xs,sizeof(xs));",
        'if(!strcmp(argv[1],"slot")) {fn_slot(SIZE_MAX);return 2;}',
        "for(size_t i=0;i<194;i++) weights[i]=SIZE_MAX;",
        'if(strcmp(argv[1],"ok")){',
        'if(!strcmp(argv[1],"sum")) e.len=8;',
        "fn_report(&e,&w);return 3;}",
        "w.len=193;if(fn_report(&e,&w))return 4;w.len=194;",
        "for(size_t i=0;i<194;i++) weights[i]=i;",
        "for(size_t j=0;j<20;j++){",
        "for(e.len=0;e.len<=8;e.len++) if(fn_report(&e,&w)!=sums[e.len])return 5;",
        "if(fn_first(0)||fn_first(SIZE_MAX)!=1||fn_first(1)!=1)return 6;",
    ]
    for n, seed, width in [
        (0, 0, 8),
        (1, 0, 2),
        (1, 1, 1),
        (255 if bits == 64 else 1, 7, 8),
    ]:
        result.extend(
            [
                f"if(fn_run({n},{seed},{width})!={model('tree', n, seed, width)})return 7;",
                f"if(fn_queue({n},{seed},{width})!={jobs(n, seed, width)})return 8;",
            ]
        )
    return (
        "\n".join(result)
        + """
    }
    for(size_t i=0;i<194;i++) if(weights[i]!=i)return 9;
    return memcmp(xs,copy,sizeof(xs))!=0;
}
"""
    )


def main(
    modes=MODES,
    generate=emit,
    *,
    module=MODULE,
    harness=driver,
    errors=ERRORS,
    states=None,
):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--bits", type=int, choices=(32, 64), default=64)
    parser.add_argument("--runner", default="")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if args.sanitize
        else []
    )
    count = Counter()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe.nova"
        path.write_text(module)
        exe = Path(work) / "probe"
        for mode in modes:
            program = generate(path, mode) + harness(args.bits)
            sp.run(
                [
                    *split(args.cc),
                    "-DNOVA_CAP=8",
                    "-std=c11",
                    "-O3",
                    *flags,
                    "-x",
                    "c",
                    "-",
                    "-o",
                    str(exe),
                ],
                input=program.encode(),
                check=True,
                timeout=90,
            )
            count["builds"] += 1
            for case in ("ok", *errors):
                if states:
                    before, after = states(case, args.bits)
                    state = path.with_name("state")
                    state.write_bytes(before)
                p = sp.run(
                    [*split(args.runner), exe, case],
                    cwd=work,
                    capture_output=True,
                    timeout=30,
                    env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
                )
                assert not p.stdout
                if states:
                    assert state.read_bytes() == after, (mode, case)
                if case == "ok":
                    assert p.returncode == 0 and not p.stderr, (
                        mode,
                        case,
                        p.returncode,
                        p.stderr,
                    )
                    count["success"] += 1
                else:
                    want = errors[case].encode()
                    assert p.returncode == -signal.SIGABRT and p.stderr.splitlines()[
                        :1
                    ] == [want], (mode, case, p.returncode, p.stderr)
                    assert args.runner or p.stderr == want + b"\n"
                    count["abort"] += 1
    print(args.bits, dict(count), flush=True)


if __name__ == "__main__":
    main()
