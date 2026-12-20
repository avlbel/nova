"""Inputs, programs and checks for the archived B task. No timed execution here."""

from array import array
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import os
import re
import signal
import subprocess as sp
from time import perf_counter_ns

from nova01 import Compiler
from trials.pick import programs
from trials.repair.native import FLAGS, SAN, invoke
from trials.weave import measure as weave
from trials.weave.oracle import level
from versus_c.residue.lower import Experiment


HERE = Path(__file__).resolve().parent
LIMIT = 2**64 - 1
TOOLCHAINS = ("gcc", "clang")
NOVA = {
    "base": (False, None),
    "shift": ("shift", None),
    "shift_joint": ("shift", "combine"),
    "offset": ("offset", None),
    "flag": ("flag", None),
    "united": ("offset", "combine"),
    "choose": (True, None),
    "joint": (False, "combine"),
    "both": (True, "combine"),
    "omit": (False, "diagnostic"),
    "omit_choose": (True, "diagnostic"),
}
FOREIGN = ("rust", "go", "goose")
MODES = (
    "base",
    "choose",
    "joint",
    "both",
    "omit",
    "omit_choose",
    "c",
    "checked",
    "hand",
    "cpp",
    *FOREIGN,
)


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str
    cuts: int = 0
    pairs: int = 0
    site: str = "2:16"

    def generate(self):
        if self.mode not in NOVA:
            return self.text
        if self.mode == "base":
            return Compiler(self.text).build(True) + programs.BRIDGE
        select, affine = NOVA[self.mode]
        compiler = Experiment(self.text, select=select, affine=affine)
        result = compiler.build(True) + programs.BRIDGE
        assert len(compiler.cuts) == self.cuts * int(bool(select))
        assert len(compiler.pairs) == self.pairs * int(affine is not None)
        return result


def primary():
    apps, _ = weave.final_programs()
    nova = weave.source(*apps["nova_B_B"])
    manual = weave.source(*apps["c_B"])
    result = {name: Kernel(nova, name, 1, 1) for name in NOVA if name in MODES}
    for mode in programs.REFS:
        result[mode] = Kernel(weave.source(*apps[mode + "_B"]), mode)
    before, _, after = manual.partition("dst[i]=")
    guards = """if (x > SIZE_MAX/3 || x*3 > SIZE_MAX-2) {
            fprintf(stderr,"2:16: Nova trap: overflow\\n");
            abort();
        }
        """
    headers = "#include <stdint.h>\n#include <stdlib.h>\n#include <stdio.h>\n"
    result["checked"] = Kernel(headers + before + guards + "dst[i]=" + after, "checked")
    result["hand"] = Kernel(
        before
        + """size_t r=(3*x+2)%43;
        dst[i]=512+(r<8 ? r+76 : r-8);
    }
}
""",
        "hand",
    )
    return {m: result[m] for m in MODES}


def digest(data):
    return sha256(data).hexdigest()


def disassembly(exe, symbol):
    return sp.check_output(
        ["objdump", "-d", "-Mintel", "--disassemble=" + symbol, "app"], cwd=exe.parent, text=True
    ).split(f"<{symbol}>:\n")[1]


def build(folder, tool, kernel, sanitize=False, *, driver=programs.DRIVER):
    mode = kernel.mode
    if mode in ("rust", "go"):
        assert not sanitize
        # The foreign libraries including their C driver use the archived build.
        record = programs.build(folder, "B", mode, "", False, source=lambda *_: kernel.text, driver=driver)
        assert record["driver"] == digest(driver.read_bytes())
        elapsed = record["ns"]
        rendered = kernel.text
    else:
        folder.mkdir()
        cxx = mode == "cpp"
        cc = {"gcc": ("cc", "g++"), "clang": ("clang", "clang++")}[tool][cxx]
        flags = FLAGS + (SAN if sanitize else [])
        if sanitize and tool == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags = flags + ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]

        def run(*cmd):
            sp.run(cmd, cwd=folder, check=True, timeout=90)

        start = perf_counter_ns()
        rendered = kernel.generate()
        if mode == "goose":
            (folder / "work.goose").write_text(rendered)
            run("goose", "--standalone", "--header", "go.h", "-o", "work.c", "work.goose")
            rendered = (folder / "work.c").read_text()
            run(
                cc,
                *flags,
                "-DGOOSE",
                "-I.",
                driver,
                "work.c",
                "-lm",
                "-ldl",
                "-lpthread",
                "-o",
                "app",
            )
        else:
            run(
                "clang" if tool == "clang" else "cc",
                *flags,
                "-std=c11",
                "-c",
                driver,
                "-o",
                "driver.o",
            )
            target = "work.cpp" if cxx else "work.c"
            (folder / target).write_text(rendered)
            extra = ()
            if getattr(kernel, "no_vectorize", False):
                extra = (
                    ("-fno-tree-loop-vectorize", "-fno-tree-slp-vectorize")
                    if tool == "gcc" else ("-fno-vectorize", "-fno-slp-vectorize")
                )
            run(cc, *flags, *extra, "-std=c++20" if cxx else "-std=c11", "-c", target, "-o", "work.o")
            run(cc, *flags, "driver.o", "work.o", "-o", "app")
        elapsed = perf_counter_ns() - start
    exe = folder / "app"
    symbol = "apply" if mode == "goose" else "batch"
    body = disassembly(exe, symbol)
    header = re.search(r"^\s*([0-9a-f]+):", body)
    return dict(
        tool=tool,
        mode=mode,
        ns=elapsed,
        size=exe.stat().st_size,
        source=digest(kernel.text.encode()),
        payload=digest(rendered.encode()),
        binary=digest(exe.read_bytes()),
        address=header.group(1),
        symbol=symbol,
        assembly=digest(body.encode()),
    )


def traps(exe, xs, site):
    p = sp.run(
        [exe, str(len(xs)), "1"],
        cwd=exe.parent,
        input=array("Q", xs).tobytes(),
        capture_output=True,
        timeout=30,
    )
    assert p.returncode == -signal.SIGABRT and not p.stdout
    assert p.stderr == f"{site}: Nova trap: overflow\n".encode(), p.stderr


def verify(exe, kernel):
    last = (LIMIT - 2) // 3
    for xs in (
        [],
        [0],
        [1],
        [4095],
        [0, 1, 42, 43, 44] * 3,
        list(range(4096)),
        [last, last - 1, last - 2, 2**32 - 1, 2**32, 0],
    ):
        assert invoke(exe, xs)[0] == [level("B", x) for x in xs]
    if kernel.mode in ("base", "choose", "joint", "both", "checked"):
        for xs in (
            [last + 1],
            [last + 2],
            [last, 0, LIMIT],
            [last + 1, last + 2],
            [LIMIT, last + 1],
        ):
            traps(exe, xs, kernel.site)
