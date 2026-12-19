"""Cross-check scalar results against a fixed-width string model. No benchmark."""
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
from syntax01 import Error
from versus_c.bits.words import WordCompiler

SEED = 191215
SOURCE = (HERE / "example.nova").read_text()
DRIVER = """
int main(void) {
    size_t input[2];
    while (fread(input, sizeof(input), 1, stdin) == 1) {
        size_t x = input[0], k = input[1];
        size_t values[] = {fn_count(x),fn_front(x),fn_back(x),fn_left(x,k),fn_right(x,k)};
        if (fwrite(values, sizeof(values), 1, stdout) != 1) return 1;
    }
    return ferror(stdin) || fflush(stdout);
}
"""


def expected(x, n, width):
    digits = format(x, f"0{width}b")
    k = n % width
    return (digits.count("1"), width-len(digits.lstrip("0")), width-len(digits.rstrip("0")),
            int(digits[k:]+digits[:k], 2), int(digits[-k:]+digits[:-k], 2))


def cases(w, full):
    stop = (1 << w)-1
    rng = Random(SEED)
    for n in [*range(2*w+2), stop-2, stop-1, stop]:
        for x in (0, stop):
            yield x, n
        for bit in range(w):
            yield 1 << bit, n
            yield stop ^ (1 << bit), n
    for x in range(1 << (16 if full else 8)):
        for n in (0, 1, w-1, w, w+1, 2*w, stop-1, stop):
            yield x, n
            yield stop-x, n
    for _ in range(131072 if full else 4096):
        yield rng.getrandbits(w), rng.getrandbits(w)


def check(cc, runner, width, full, sanitize):
    if sys.byteorder != "little":
        raise RuntimeError("little endian host and target required")
    ty = {32: "I", 64: "Q"}[width]
    inputs, answers = array(ty), array(ty)
    assert inputs.itemsize*8 == width
    for x, n in cases(width, full):
        inputs.extend((x, n))
        answers.extend(expected(x, n, width))
    print(width, len(inputs)//2, sha256(inputs).hexdigest(), sha256(answers).hexdigest(), flush=True)
    flags = ["-O3", "-std=c11"]
    if sanitize:
        flags.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"])
    for mode in ("portable", "auto", "swar"):
        c = WordCompiler(SOURCE, mode)
        source = c.build(True)+f'_Static_assert(SIZE_MAX == UINT{width}_MAX, "target");\n'+DRIVER
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"app"
            sp.run([*shlex.split(cc), *flags, "-x", "c", "-", "-o", exe], input=source.encode(), check=True)
            response = sp.run([*shlex.split(runner), exe], cwd=tmp, input=inputs.tobytes(),
                              stdout=sp.PIPE, check=True, timeout=180)
            got = array(ty)
            got.frombytes(response.stdout)
            assert len(got) == len(answers), (mode, len(got), len(answers))
            if got != answers:
                i = next(i for i, v in enumerate(got) if v != answers[i])
                j = 2*(i//5)
                raise AssertionError((mode, inputs[j:j+2], i%5, got[i], answers[i]))
            print(mode, "ok", len(got), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="cc", help="compiler command with optional target flags")
    parser.add_argument("--runner", default="", help="absolute path, optional flags")
    parser.add_argument("--width", type=int, default=64, choices=(32, 64))
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--inspect", action="store_true")
    action.add_argument("--emit-c", action="store_true")
    parser.add_argument("--facts", action="store_true", help="opt in to word interval analysis")
    parser.add_argument("--source", type=Path, help="trusted Nova library, defaults to example.nova")
    parser.add_argument("--mode", choices=("portable", "auto", "swar"))
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.inspect or args.emit_c:
        if args.full or args.sanitize or args.cc != "cc" or args.runner or args.width != 64:
            parser.error("inspection and C generation are separate from binary verification")
        import json
        try:
            src = SOURCE if not args.source else args.source.read_text(encoding="utf8")
            if args.facts:
                from versus_c.bits.facts import analyze
                code, info = analyze(src,args.mode or "auto")
            else:
                comp = WordCompiler(src, args.mode or "auto")
                code, info = comp.build(library=True), comp.info
            sys.stdout.write(json.dumps(info, indent=2)+"\n" if args.inspect else code)
        except (Error, OSError, UnicodeError, RecursionError) as err:
            parser.exit(1, f"{err}\n")
    elif args.source or args.mode or args.facts:
        parser.error("--source, --mode and --facts require --inspect or --emit-c")
    else:
        check(args.cc, args.runner, args.width, args.full, args.sanitize)
