"""Fresh buffers vs allocation hoisted out of the batch loop."""

from bench import Path, app, goose, measure, writer, sp, tempfile, lang
from nova01 import Compiler


def source(ext, reuse):
    src = Path("lines." + ext).read_text()
    if not reuse:
        return src
    # Move the two declarations to the enclosing scope and clear both arrays.
    rows = src.splitlines()
    start = next(i for i, row in enumerate(rows) if "ends =" in row or "ends:" in row)
    clear = {
        "rs": "ends.clear(); text.clear();",
        "goose": "ends.clear(); text.clear();",
        "nova": "ends.truncate(0)\n        text.truncate(0)",
    }[ext]
    return "\n".join(
        rows[: start - 1]
        + [x[4:] for x in rows[start : start + 2]]
        + [rows[start - 1], "        " + clear]
        + rows[start + 2 :]
    )


def builds(d):
    result = {}
    for reuse in (False, True):
        suffix = "_reuse" if reuse else "_fresh"
        for mode, cc in [("cpp", "g++"), ("c", "cc")]:
            obj = d / "lines.o"
            sp.run(
                [
                    cc,
                    *lang.FLAGS,
                    *(["-DREUSE"] if reuse else []),
                    "-c",
                    "lines.c",
                    "-o",
                    obj,
                ],
                check=True,
            )
            result[mode + suffix] = app(
                d,
                mode + suffix,
                header,
                [obj] + (["-lstdc++"] if mode == "cpp" else []),
            )
        rust = d / "lines.rs"
        rust.write_text(source("rs", reuse))
        sp.run(
            [
                "rustc",
                "--edition=2021",
                "-Copt-level=3",
                "-Ctarget-cpu=native",
                "--crate-type=staticlib",
                rust,
                "-o",
                d / "lines.a",
            ],
            check=True,
        )
        result["rust" + suffix] = app(d, "rust" + suffix, header, [d / "lines.a"])
        result["goose" + suffix] = goose(
            d, "goose" + suffix, source("goose", reuse), "lines", "8"
        )
        code = Compiler(source("nova", reuse), opt_ranges=True).build(True)
        result["nova" + suffix] = app(
            d, "nova" + suffix, code + "\n#define CELL_BYTES 8\n"
        )
    return result


header = "extern size_t fn_run(size_t,size_t,size_t);\n#define CELL_BYTES 8\n"


def model(n, seed, w):
    h = 0
    for i in range(n):
        score = 0
        for j in range(8):
            x = seed + i + j
            line = bytes(65 + (x + k) % 26 for k in range(w + x % 4))
            score += sum(line) * (j + 1)
        h = (h * 65537 + score) % 1000000007
    return h


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, open("lines.csv", "w") as f:
        apps = builds(Path(tmp))
        out = writer(f)
        cases = [
            ((n, s, w), model(n, s, w))
            for n in (0, 1, 7, 43, 201)
            for s in (0, 7, 293)
            for w in (0, 1, 7, 128)
        ]
        for n, w in [(200000, 1), (6000, 128)]:
            measure(out, "lines", apps, cases, n, w, 21)
