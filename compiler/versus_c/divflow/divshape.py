"""Diagnose GCC x86-64 loop shapes for the paired streams. No timed calls."""
from array import array
import csv
from hashlib import sha256
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

import kernels  # Bind the original P3 sources and ABI.
import recurrence
from recurrence import foreign

ROOT = Path(recurrence.__file__).resolve().parent
DRIVER = ROOT.parent/"bundle"/"driver.c"
CC = ["gcc", "-O3", "-march=native"]
PROBE = r"""
#include "work.c"
#include <inttypes.h>
int main(int argc, char **argv) {
    for (int i = 1; i < argc; ++i) {
        uint64_t d = strtoull(argv[i], 0, 10);
        uint8_t more;
        uint64_t magic = gs_divu_gen(d, &more);
        printf("%" PRIu64 " 0x%" PRIx64 " %u\n", d, magic, (unsigned)more);
    }
    return 0;
}
"""


def loop(app, name, prepared):
    """Select a single backward 'jne' containing the expected GCC 14.2 instructions."""
    text = sp.check_output(["objdump", "-d", "-Mintel", "--no-show-raw-insn",
                            "--disassemble="+name, app], text=True)
    ops = {}
    found = []
    for line in text.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(\w+)\s*(.*)", line)
        if not m:
            continue
        pc, op, args = m.groups()
        ops[pc] = (op, line)
        if op != "jne":
            continue
        target = args.split()[0]
        if target not in ops:
            continue
        body = list(ops.values())[list(ops).index(target):]
        kinds = [instr for instr, _ in body]
        # d=130, no correction. Exclude shift-only, add and hardware-divide arms.
        if prepared:
            ok = (kinds.count("mul") == kinds.count("shrx") == 3 and
                  kinds.count("imul") >= 3 and "shr" not in kinds and "div" not in kinds)
        else:
            ok = kinds.count("div") == 3
        if ok:
            found.append("\n".join(raw for _, raw in body))
    if len(found) != 1:
        raise ValueError(f"{name}: inspect this build manually\n{text}")
    return found[0]


def archived(task, mode, series):
    with (ROOT/series/"builds.csv").open() as f:
        [row] = [r for r in csv.DictReader(f) if r["mode"] == mode and r["task"] == task]
    return row["binary"]


def check(folder, task):
    def gcc(*args):
        sp.run([*CC, *args], cwd=folder, check=True)

    def app(mode, objects):
        extra = [] if mode == "c" else ["-DGOOSE"]
        gcc("-std=c11", *extra, "-I.", "-c", DRIVER, "-o", "driver.o")
        gcc("-std=c11", "driver.o", *objects, "-o", mode)
        exe = folder/mode
        if mode != "fallback":
            digest = sha256(exe.read_bytes()).hexdigest()
            print(task, mode, digest, "first/repeat",
                  *(digest == archived(task, mode, run) for run in ("first", "repeat")))
            assert all(digest == archived(task,mode,run) for run in ("first","repeat"))
        prefix = "apply" if mode == "c" else "client"
        bodies = [loop(exe, prefix+str(i), mode == "goose") for i in range(8)]
        print(task, mode, len(bodies), "matched loops, example", prefix+"0")
        print(bodies[0])
        xs = [0, 1, 2**64-1, 65519, 129, 128, 127] * 64
        return [sp.check_output([exe], input=array("Q", [len(xs), m, limit, 0, *xs]).tobytes())
                for m in (0, len(xs)-1, len(xs)+1) for limit in (125, 126, 128)]

    direct = app("c", foreign.build(folder, task, "c", CC[1:]))
    args = foreign.build(folder, task, "goose", CC[1:])
    source = (folder/"work.c").read_text()
    for i in range(8):
        body = source.split(f"static gs_i64 client{i}_g(void *xs_g_data,")[1].split("\n}")[0]
        assert body.count("gs_divu_gen(") == 1 and body.count("gs_divu_q(") == 3
        assert body.index("t4[0] = prev_g;") < body.index("gs_divu_gen(") < body.index("for (;;)")
        if not i:
            print(*(s for s in body.splitlines() if "gs_divu_" in s or "for (;;)" in s), sep="\n")
    (folder/"probe.c").write_text(PROBE)
    gcc("-std=gnu11", "probe.c", *foreign.LIBS, "-o", "probe")
    table = sp.check_output([folder/"probe", "127", "128", "130", "65520"], text=True)
    print("divisor magic more\n"+table, end="")
    assert [int(r.split()[-1]) for r in table.splitlines()] == [70,7,7,79]
    assert table.splitlines()[2] == "130 0xfc0fc0fc0fc0fc10 7"
    assert app("goose", args) == direct
    gcc("-std=gnu11", "-U__SIZEOF_INT128__", "-c", "work.c", "-o", "plain.o")
    assert app("fallback", ["plain.o" if a == "work.o" else a for a in args]) == direct


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    recurrence.configure()
    for task in "ER":
        with TemporaryDirectory() as tmp:
            check(Path(tmp), task)
