"""Cross-check read-only array functions on protected memory, including errors."""

import argparse
import os
from pathlib import Path
import tempfile

import borrow_check as bc
from versus_c.llvm01 import borrow


def probe(module, names, samples, lower):
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    bc.target()
    header = "".join(f"extern size_t fn_{name}(A *);\n" for name in names)
    header += (
        "static size_t read_one(size_t op, A *a, size_t i, size_t d) { switch(op) {\n"
    )
    header += "".join(
        f"case {k}: return fn_{name}(a);\n" for k, name in enumerate(names)
    )
    header += "default: exit(8); } }\n"
    ordinary, answers, faults = [], [], []
    for name, xs, result in samples():
        for null in range(1 if xs else 2):
            raw = (
                " ".join(map(str, [names.index(name), 0, 0, null, len(xs), *xs])) + "\n"
            ).encode()
            if isinstance(result, tuple):
                site, why = result
                faults.append((raw, f"{site}: Nova trap: {why}\n".encode()))
            else:
                ordinary.append(raw)
                answers.append(f"{result}\n".encode())
    vectors = ordinary, b"".join(answers), faults
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        (tmp / "extra_reads.h").write_text(header)
        obj = tmp / "probe.o"
        src = tmp / "probe.c"
        src.write_text(
            bc.optimize(module, compact=True, library=True)[0].build(True) + bc.ASSERTS
        )

        def run(label, cc):
            bc.exercise(tmp, label, cc, obj, vectors, san=args.sanitize, extra=True)

        for cc in ("cc", "clang"):
            bc.build_c(cc, "-fPIC", "-c", src, "-o", obj, san=args.sanitize)
            run(cc, cc)
        variants = lower if isinstance(lower, dict) else {"candidate": lower}
        for name, generator in (("base", borrow.lower), *variants.items()):
            for multi in (False, True):
                ir = generator(module, library=True, multiple=multi)
                if args.sanitize:
                    bc.instrument(tmp, obj, ir)
                    run(f"ASan-{name}-{multi}", "clang")
                    continue
                for lib in args.lib or [os.environ["NOVA_LLVM_LIB"]]:
                    os.environ["NOVA_LLVM_LIB"] = lib
                    bc.write_object(ir, obj)
                    run(f"{Path(lib).name}-{name}-{multi}", "cc")
