"""Differential checks of the opt-in bounds analysis, including exact trap locations."""

import argparse
from array import array
from hashlib import sha256
from pathlib import Path
from random import Random
import shlex
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.bits.check import expected
from versus_c.bits.facts import analyze
from versus_c.bits.words import WordCompiler

SOURCE = (HERE / "facts.nova").read_text()
LENGTHS = (0, 1, 8, 9, 31, 32, 33, 63, 64, 65)
DRIVER = """
int main(int argc, char **argv) {
    size_t d[65], pair[2];
    for (size_t i=0; i<65; ++i) d[i] = 1000+i;
    Array_0_usize xs = {.len=65,.data=d};
    if (argc > 1) {
        if (argv[1][0] == 'a') return fn_argument(&xs,0);
        xs.len=64;
        return fn_short(&xs,0);
    }
    while (fread(pair, sizeof pair, 1, stdin) == 1) {
        size_t n = pair[0], x = pair[1];
        xs.len = n;
        size_t values[] = {
            fn_size(x), fn_bucket(&xs,x), fn_narrow(&xs,x),
            n == 64 && !x && sizeof(size_t)==8 ? SIZE_MAX : fn_short(&xs,x),
            n >= 65 && !x ? SIZE_MAX : fn_argument(&xs,x)
        };
        if (fwrite(values, sizeof values, 1, stdout) != 1) return 1;
    }
    return ferror(stdin) || fflush(stdout);
}
"""


def vectors(width):
    stop = (1 << width) - 1
    rng = Random(191223)
    values = [0, 1, stop, 255, 256, 257]
    for i in range(width):
        values.extend((1 << i, stop ^ (1 << i)))
    values.extend(rng.getrandbits(width) for _ in range(8192))
    t = "I" if width == 32 else "Q"
    inputs, answers = array(t), array(t)
    assert inputs.itemsize * 8 == width and sys.byteorder == "little"
    for x in values:
        count, _, back, *_ = expected(x, 0, width)
        small = expected(x % 256, 0, width)[0]
        front = expected(1 // x, 0, width)[1] if x else None
        for n in LENGTHS:
            inputs.extend((n, x))
            answers.extend(
                (
                    count + 1,
                    1000 + count if n >= 65 else 0,
                    1000 + small if n >= 9 else 0,
                    0 if n < 64 else (1000 + back if back < n else stop),
                    0 if n < 65 else (1000 + front if x else stop),
                )
            )
    return inputs, answers


def check(cc, runner, width, sanitize):
    inputs, answers = vectors(width)
    print(width, len(inputs) // 2, sha256(inputs).hexdigest(), sha256(answers).hexdigest())
    flags = ["-O3", "-std=c11"]
    if sanitize:
        flags.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"])
    traps = {"argument": b"24:33: Nova trap: zero divisor"}
    if width == 64:
        traps["short"] = b"18:16: Nova trap: index out of range"
    for mode in ("auto", "swar", "portable"):
        for stage, c in (
            ("base", WordCompiler(SOURCE, mode).build(True)),
            ("facts", analyze(SOURCE, mode)[0]),
        ):
            source = c + f'_Static_assert(SIZE_MAX == UINT{width}_MAX, "target");\n' + DRIVER
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / "app"
                sp.run(
                    [*shlex.split(cc), *flags, "-x", "c", "-", "-o", exe],
                    input=source.encode(),
                    check=True,
                )
                cmd = [*shlex.split(runner), exe]
                response = sp.run(
                    cmd,
                    cwd=tmp,
                    input=inputs.tobytes(),
                    capture_output=True,
                    check=True,
                    timeout=60,
                )
                assert not response.stderr, response.stderr
                assert response.stdout == answers.tobytes(), (mode, stage, width)
                for key, message in traps.items():
                    result = sp.run([*cmd, key], cwd=tmp, capture_output=True, timeout=10)
                    assert result.returncode == -6 and not result.stdout, result
                    assert result.stderr.splitlines()[0] == message, result.stderr
                print(mode, stage, "ok", len(answers), "traps", len(traps))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--width", type=int, default=64, choices=(32, 64))
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    check(args.cc, args.runner, args.width, args.sanitize)
