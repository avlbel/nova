"""Check which reductions were vectorized, matching the release objects."""

from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from vector_time import sc, db, vec, ARCHIVE


def diagnose(tmp):
    old = {
        (r["mode"], r["link"]): r["obj"]
        for r in db.runtime.read(db.HERE / ARCHIVE / "builds.csv")
    }
    source = tmp / "work.c"
    code, _ = vec.emit(sc.BASE, "omp")
    # Diagnostic variants only. Move the read of data out of the selected loop.
    prefix, branch = code.split("#pragma omp", 1)
    body, rest = branch.split("} else {", 1)
    assert body.count("v_events->data") == 2
    hoisted = (
        prefix
        + "const S_Item *const nv_base=v_events->data;\n#pragma omp"
        + body.replace("v_events->data", "nv_base")
        + "} else {"
        + rest
    )
    simd = ["-fsimd-cost-model=unlimited"]
    dynamic = ["-fvect-cost-model=dynamic"]
    for cc, key, text, extra in [
        ("gcc", "omp", code, []),
        ("clang", "cl_omp", code, []),
        ("gcc", "unlimited", code, simd),
        ("gcc", "dynamic", code, dynamic),
        ("gcc", "pointer", hoisted, []),
        ("gcc", "pointer-unlimited", hoisted, simd),
        ("gcc", "pointer-dynamic", hoisted, dynamic),
    ]:
        source.write_text(text)
        loc = next(n for n, s in enumerate(text.splitlines(), 1) if "#pragma omp" in s)
        remark = "-fopt-info-vec-all" if cc == "gcc" else "-Rpass=loop-vectorize"
        cmd = [
            cc,
            *db.FLAGS,
            *vec.flags("omp"),
            *extra,
            remark,
            "-std=c11",
            "-I",
            db.HERE,
            "-c",
            "work.c",
            "-o",
            "work.o",
        ]
        proc = sp.run(
            cmd, cwd=tmp, capture_output=True, check=True, text=True, env=env()
        )
        digest = db.digest(tmp / "work.o")
        if key in ("omp", "cl_omp"):
            assert digest == old[key, "ld"] == old[key, "lld"]
        print(key, digest)
        for msg in proc.stderr.splitlines():
            if any(msg.startswith(f"work.c:{i}:") for i in range(loc, loc + 3)):
                print(msg)
        asm = sp.check_output(
            ["objdump", "-d", "--disassemble=fn_work", "work.o"], text=True, cwd=tmp
        )
        print(
            "pcmpeqd",
            asm.count("pcmpeqd"),
            "paddq",
            asm.count("paddq"),
            "setne",
            asm.count("setne"),
        )


def env():
    import os

    return dict(os.environ, LC_ALL="C")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with TemporaryDirectory() as work:
        diagnose(Path(work))
