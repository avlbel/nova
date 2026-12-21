"""Observe each conditional fact at the original read, before its projection."""

import argparse
from collections import Counter
import os
from pathlib import Path
from random import Random
from shlex import split
import signal
import subprocess as sp
import tempfile
from unittest.mock import patch

from field_audit import HERE, analyze, optimize
import ir01
from propagate01 import Local, Output
from versus_c.records import validate
from versus_c.records.domain import TASKS, source

# input columns, fields, output columns, entry, C element suffix, first write
EXTRA = {
    "shelf": (1, 1, 1, "classify", "Bin", "13:9"),
    "clock": (2, 3, 3, "split", "Stamp", "14:9"),
    "stock": (3, 1, 2, "run", "Record", "17:9"),
}


def observe(text, count, defect=None):
    seen = set()
    probes = {}
    original = ir01.checks

    def inspect(ir, plan, normalize):
        original(ir, plan, normalize)
        for f in analyze(ir):
            counter = ir.ops[f.counter].tag
            limit = ir.ops[f.limit].tag
            guard = f"v_{counter} < v_{limit}->len"
            lo, hi = f.interval
            if defect == "suffix":
                guard = "1"
            elif defect == "maximum":
                hi -= 1
            probes[ir.sites[f.read]] = guard, lo, hi

    class Probe(Local):
        def eval(self, x, want=None):
            value = super().eval(x, want)
            if id(x) in probes:
                seen.add(id(x))
                guard, lo, hi = probes[id(x)]
                self.lines.append(
                    f"if ({guard}) check({value.c} >= UINT64_C({lo}) && "
                    f'{value.c} <= UINT64_C({hi}),"field probe","{x.pos}");'
                )
            return value

    with (
        patch.object(ir01, "checks", inspect),
        patch.object(Output, "local_class", Probe),
    ):
        code = optimize(text, compact=True)[0].build(True)
    assert (
        len(probes) == count
        and seen == probes.keys()
        and code.count('"field probe"') == count
    )
    return code


def driver(key, bits):
    inputs, fields, outputs, entry, tag, _ = EXTRA[key]
    parts = [
        "#include <fcntl.h>",
        "#include <sys/mman.h>",
        "#include <unistd.h>",
        f'_Static_assert(sizeof(size_t)*8=={bits},"word");',
        f'_Static_assert(sizeof(S_{tag})=={fields}*sizeof(size_t),"layout");',
        "int main(int argc,char **argv){",
        f"if(argc!={inputs + outputs + 4}) return 2;",
        'int fd=open("state",O_RDWR); if(fd<0) return 3;',
        "size_t n=strtoull(argv[2],NULL,10);",
        f"size_t bytes=({inputs + fields + outputs}*n+4)*sizeof(size_t);",
        "size_t *data=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);",
        "if(data==MAP_FAILED) return 4;",
    ]
    args = []
    offset = 0
    for j in range(inputs + 1 + outputs):
        ty = tag if j == inputs else "usize"
        cast = f"(S_{tag}*)" if j == inputs else ""
        parts.append(
            f"Array_0_{ty} a{j}={{.data={cast}(data+{offset}*n),.len=atoi(argv[{3 + j}])}};"
        )
        args.append(f"&a{j}")
        offset += fields if j == inputs else 1
    parts.append(f"data[{offset}*n]=fn_{entry}({','.join(args)});")
    parts.append("return munmap(data,bytes) || close(fd);}")
    return "\n".join(parts)


def oracle(key, row):
    if key == "shelf":
        return ((row[0] & 2047) * 12 + 5,)
    if key == "clock":
        return (row[0] % 86400, row[1] % 257, row[0])
    assert key == "stock"
    return (sum(x & 4095 for x in row),)


def project(key, values):
    value = values[0]
    if key == "shelf":
        return (value // 37,)
    if key == "clock":
        return (*divmod(value, 60), values[1])
    return ((value + 23) // 24, -value % 24)


def fixtures(key, changed, top):
    inputs, fields, outputs, _, _, store = EXTRA[key]
    rng = Random(201277)
    edge = [0, top, 2047, 2048, 86399, 86400, 256, 257, 2**32 & top]
    for n in (0, 1, 2, 9, 31, 127):
        rows = [
            tuple([edge[i]] * inputs)
            if i < len(edge)
            else tuple(rng.randint(0, top) for _ in range(inputs))
            for i in range(n)
        ]
        for m in sorted({0, n // 2, max(0, n - 1), n}):
            caps = [m] + [n] * (inputs + outputs)
            # Old values chosen to include both valid and overflowing tails.
            for marker in (top, 137):
                state = [marker] * ((fields + outputs) * n + 4)
                for i in range(m):
                    state[i * fields : (i + 1) * fields] = oracle(key, rows[i])
                stop = ""
                for j in range(outputs):
                    for i in range(n):
                        vals = state[i * fields : (i + 1) * fields]
                        if key == "stock" and vals[0] > top - 23:
                            stop = "6:13: Nova trap: overflow"
                            break
                        state[(fields + j) * n + i] = project(key, vals)[j]
                    if stop:
                        break
                if not stop:
                    state[-4] = n
                yield "P", rows, caps, marker, state, stop
        if n:
            # One record too few, all projections too short too.
            caps = [n] * inputs + [n - 1] + [0] * outputs
            state = [top] * ((fields + outputs) * n + 4)
            for i in range(n - 1):
                state[i * fields : (i + 1) * fields] = oracle(key, rows[i])
            yield "P", rows, caps, top, state, store + ": Nova trap: index out of range"


def cases(task, changed, top):
    yield from validate.cases(task, changed, top)
    rng = Random(201278)
    w = validate.width(task)
    n = 113
    rows = [tuple(rng.randint(0, top) for _ in range(w)) for _ in range(n)]
    for m in (0, 1, 51, 112, 113):
        caps = [m] + [n] * (w + 2)
        want, stop = validate.oracle(task, changed, rows, caps, 137, top)
        yield "P", rows, caps, 137, want, stop


def build(code, exe, args):
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if args.sanitize
        else []
    )
    sp.run(
        [*split(args.cc), "-std=c11", "-O3", *flags, "-x", "c", "-", "-o", str(exe)],
        input=code.encode(),
        check=True,
        timeout=90,
    )


def negative(exe, args):
    for defect, length in (("suffix", 0), ("maximum", 1)):
        code = observe((HERE / "shelf.nova").read_text(), 1, defect)
        code += f"""
int main(void){{
    size_t x=SIZE_MAX,y=0;
    S_Bin b={{.f_location=SIZE_MAX}};
    Array_0_usize keys={{.data=&x,.len={length}}},dest={{.data=&y,.len=1}};
    Array_0_Bin bins={{.data=&b,.len=1}};
    fn_classify(&keys,&bins,&dest);
    return 0;
}}
"""
        build(code, exe, args)
        p = sp.run(
            [*split(args.runner), exe],
            cwd=exe.parent,
            capture_output=True,
            timeout=30,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert p.returncode == -signal.SIGABRT and p.stderr.splitlines()[:1] == [
            b"18:25: Nova trap: field probe"
        ], (defect, p.stderr)


def programs(bits):
    for key in TASKS:
        yield key, source(key), 2, validate.driver(key, bits), cases
    for key, spec in EXTRA.items():
        path = (
            HERE.parent / "pipeline/stock.nova"
            if key == "stock"
            else HERE / f"{key}.nova"
        )
        yield key, path.read_text(), spec[2], driver(key, bits), fixtures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--bits", type=int, choices=(32, 64), default=64)
    parser.add_argument("--runner", default="")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    count = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        for key, text, sites, harness, data in programs(args.bits):
            for code in (
                optimize(text, compact=True)[0].build(True),
                observe(text, sites),
            ):
                build(code + "\n" + harness, exe, args)
                count.update(
                    validate.exercise(key, False, exe, args.bits, args.runner, data)
                )
                count["builds"] += 1
        negative(exe, args)
        count["negative"] = 2
    print(args.bits, dict(count), flush=True)


if __name__ == "__main__":
    main()
