"""Isolate binding of a small helper in the invoice loop on Linux x86-64."""

import argparse
import json
import os
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns

from batch import Batch, HERE, HOST, Scalar, cli, digest, disassembly, invoice, program, ratios
from ir01 import optimize
from trials.repair.native import SAN

PIC = ["-O2", "-fPIC"]
PIE = ["-O2", "-fPIE"]
LOCAL = PIC + ["-fno-semantic-interposition"]
MODES = {
    "c": PIC, "external": PIC, "nova": PIC,
    "c_pie": PIE, "nova_pie": PIE, "c_local": LOCAL, "nova_local": LOCAL,
}
PAIRS = (
    ("c", "c"), ("c", "external"), ("c", "nova"), ("external", "nova"),
    ("nova", "nova_pie"), ("nova", "nova_local"), ("c_pie", "nova_pie"),
    ("c_local", "nova_local"), ("c", "c_pie"),
)
SHIM = """#include <stddef.h>
size_t charge(size_t x) { return 73; }
size_t fn_charge(size_t x) { return 73; }
"""


class Variant(Batch):
    def generate(self):
        if self.mode.startswith("nova"):
            return optimize(self.text, library=True, compact=True)[0].build(True)
        return self.text


def problem():
    sample = invoice(False)
    sample.kernels = {
        m: Variant(
            program("nova") if m.startswith("nova") else
            program("c").replace("static size_t charge", "size_t charge") if m == "external"
            else program("c"), m
        )
        for m in MODES
    }
    sample.pairs = PAIRS
    return sample


def preempt(folder):
    """Test only our freshly built shared object with our own helper."""
    def run(*cmd, **kw):
        return sp.run(cmd, check=True, cwd=folder, capture_output=True, timeout=30, **kw)

    (folder / "test.c").write_text(SHIM)
    run("gcc", *PIC, "-std=c11", "-shared", "test.c", "-o", "test.so")
    run("gcc", "-shared", "work.o", "-o", "libwork.so")
    run("gcc", *PIC, "-std=c11", "driver.c", "-L.", "-lwork", "-Wl,-rpath,$ORIGIN", "-o", "probe")
    result = run("./probe", "1", "1", input=bytes(8))
    assert result.stdout == bytes(8)
    env = {"LC_ALL": "C", "LD_PRELOAD": str(folder / "test.so")}
    replaced = run("./probe", "1", "1", input=bytes(8), env=env)
    word = int.from_bytes(replaced.stdout, "little")
    assert len(replaced.stdout) == 8 and word in (0, 73)
    return word


def compile_one(folder, tool, kernel, sanitize, host):
    folder.mkdir()
    mode = kernel.mode
    nova = mode.startswith("nova")
    prefix = b"#define NOVA\n" if nova else b""
    (folder / "driver.c").write_bytes(prefix + host)
    flags = list(MODES[mode])
    link = PIC.copy()
    if sanitize:
        extra = SAN[:-1]
        if tool == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            extra += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        flags += extra
        link += extra + ["-no-pie"]

    def run(*cmd):
        sp.run(cmd, cwd=folder, check=True, timeout=45)

    start = perf_counter_ns()
    text = kernel.generate()
    (folder / "work.c").write_text(text)
    run(tool, *flags, "-std=c11", "-c", "work.c", "-o", "work.o")
    run(tool if sanitize else "gcc", *link, "-std=c11", "driver.c", "work.o",
        "-lm", "-ldl", "-lpthread", "-o", "app")
    elapsed = perf_counter_ns() - start
    exe = folder / "app"
    body = disassembly(exe, "fn_work")
    helper = "fn_charge" if nova else "charge"
    exports = sp.check_output(["nm", "-g", "--defined-only", folder / "work.o"], text=True).split()
    assert "fn_work" in exports and (helper in exports) == (nova or mode == "external")
    if not sanitize:
        assert "<fn_work>" in disassembly(exe, "main")
    witness = "-" if sanitize or flags == PIE else preempt(folder)
    return dict(
        tool=tool, mode=mode, ns=elapsed, size=exe.stat().st_size,
        source=digest(kernel.text.encode()), payload=digest(text.encode()),
        obj=digest((folder / "work.o").read_bytes()), binary=digest(exe.read_bytes()),
        symbol="fn_work", assembly=digest(body.encode()), call=int(f"<{helper}>" in body),
        replacement=witness,
    )


class Binding(Scalar):
    builder = staticmethod(compile_one)

    def metadata(self, cpu):
        env = super().metadata(cpu)
        env.update(options=MODES, shim=digest(SHIM.encode()))
        return env

    def replay(self, root):
        env = json.loads((root / "env.json").read_text())
        assert env["options"] == MODES and env["shim"] == digest(SHIM.encode())
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("tool a b min median worst peak_KiB")
    for tool in ("gcc", "clang"):
        for a, b in PAIRS:
            rows = [g for (_, cc, _, x, y), g in groups.items() if (cc, x, y) == (tool, a, b)]
            vals = [ratios(g)[0] for g in rows]
            peak = max(row[4] for g in rows for row in g)
            print(tool, a, b, f"{min(vals):.4f} {median(vals):.4f} {max(vals):.4f}", peak)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    study = Binding({"invoice": problem()}, 201664 + opts.second, 24, HOST)
    cli(study, HERE / ("binding2" if opts.second else "binding1"), report)
