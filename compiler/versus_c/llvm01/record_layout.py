"""Cross-check sizes, alignment and offsets without running an array algorithm."""

import argparse
from itertools import product
import os
from pathlib import Path
import subprocess as sp
import tempfile

import build
from nova01 import Compiler, ctype
from llvm_backend01.records import Shape


def gep(cell, index):
    return f"i64 ptrtoint (ptr getelementptr ({cell}, ptr null, {index}) to i64)"


def programs():
    declarations = []
    count = 0
    for n in range(1, 7):
        for types in product(("usize", "i32", "bool"), repeat=n):
            fields = "\n".join(f"a{i}: {t}" for i, t in enumerate(types))
            declarations.append(f"struct Row{count} {{\n{fields}\n}}\n")
            count += 1
    comp = Compiler("".join(declarations), compact=True)
    code = [comp.build(True), "#include <stddef.h>"]
    actual = []
    expected = []
    for name in comp.records:
        layout = Shape(comp, name)
        t = ctype(name)
        actual.extend(
            [
                gep(layout.cell, "i64 1"),
                gep("{ i8, " + layout.cell + " }", "i64 0, i32 1"),
            ]
        )
        expected.extend([f"sizeof({t})", f"_Alignof({t})"])
        values = [layout.width, layout.alignment]
        for i, (key, offset) in enumerate(layout.offset.items()):
            actual.append(gep(layout.cell, f"i64 0, i32 {i}"))
            expected.append(f"offsetof({t}, f_{key})")
            values.append(offset)
        for expr, value in zip(expected[-len(values) :], values, strict=True):
            code.append(f'_Static_assert({expr} == {value}, "{name}");')
    total = len(expected)
    ir = f"@actual = constant [{total} x i64] [\n" + ",\n".join(actual) + "\n]\n"
    code.append(f"extern const size_t actual[{total}];")
    code.append("static const size_t expected[] = {\n" + ",\n".join(expected) + "};")
    code.append("""int main(void) {
    for (size_t i = 0; i < sizeof(expected)/sizeof(*expected); ++i) {
        if (expected[i] != actual[i]) {
            fprintf(stderr, "%zu: expected %zu got %zu\\n", i, expected[i], actual[i]);
            return 1;
        }
    }
    return 0;
}""")
    return ir, "\n".join(code) + "\n", count, total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", action="append")
    args = parser.parse_args()
    ir, source, count, total = programs()
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        c = tmp / "sizes.c"
        obj = tmp / "offsets.o"
        exe = tmp / "check"
        c.write_text(source)
        for lib in args.lib or [os.environ["NOVA_LLVM_LIB"]]:
            os.environ["NOVA_LLVM_LIB"] = lib
            build.write_object(ir, obj)
            for cc in ("cc", "clang"):
                sp.run([cc, "-std=c11", "-O2", c, obj, "-o", exe], check=True)
                sp.run([exe], check=True)
                print(Path(lib).name, cc, count, total)


if __name__ == "__main__":
    main()
