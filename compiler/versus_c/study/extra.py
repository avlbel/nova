"""Nested strings and Nova-only controls on the same small, bounded inputs."""

import re
from scratch import Compiler, model, source, header
from bench import Path, app, goose, measure, writer, sp, tempfile, lang


def specialize(base, mask):
    s = base
    if mask & 1:
        s, n = re.subn(r'^check\(.*,"overflow",.*$', "", s, flags=re.M)
        assert n > 0
    if mask & 2:
        s, n = re.subn(r'index_of\((t\d+),v_\w+.len,"[0-9:]+"\)', r"\1", s)
        assert n == 3
    if mask & 4:
        # Frame is private. Reserve an upper bound once per batch.
        for name, count in [("v_ends", "8"), ("v_text", "8*(v_w+3)")]:
            s, n = re.subn(
                rf"^resize_frame\({name}.frame,{name}.len\+1,.*$", "", s, flags=re.M
            )
            assert n == 1
            s, n = re.subn(
                rf"Array_0_usize {name}=t\d+;",
                rf'\g<0> resize_frame({name}.frame,{count},"batch");',
                s,
            )
            assert n == 1
    s = s.replace(
        "size_t v_w) {",
        "size_t v_w) { if(v_w>128 || v_n>200000 || v_seed>10000) abort();",
    )
    assert "v_seed>10000" in s
    return s


def build(d):
    apps = {}
    for mode, cc in [("cpp", "g++"), ("c", "cc")]:
        obj = d / "strings.o"
        sp.run([cc, *lang.FLAGS, "-c", "strings.c", "-o", obj], check=True)
        apps[mode] = app(
            d,
            mode,
            header.replace("BYTES 8", "BYTES 1"),
            [obj] + (["-lstdc++"] if mode == "cpp" else []),
        )
    sp.run(
        [
            "rustc",
            "--edition=2021",
            "-Copt-level=3",
            "-Ctarget-cpu=native",
            "--crate-type=staticlib",
            "strings.rs",
            "-o",
            d / "strings.a",
        ],
        check=True,
    )
    apps["rust"] = app(
        d, "rust", header.replace("BYTES 8", "BYTES 1"), [d / "strings.a"]
    )
    apps["goose"] = goose(d, "goose", Path("strings.goose").read_text(), "strings", "1")
    src = source("nova", False)
    # Match the forward row order used by Goose's variable-size elements.
    start = src.index("        while j > 0")
    src = src[:start] + src[start:].replace(
        "while j > 0 {\n            j = j - 1", "j = 0\n        while j < 8 {"
    ).replace(
        "        }\n        hash", "            j = j + 1\n        }\n        hash"
    )
    code = Compiler(src, opt_ranges=False).build(True) + "\n#define CELL_BYTES 8\n"
    apps["nova_flat"] = app(d, "nova_flat", code)
    # Independent sweep on the original reverse-order, two-array workload.
    base = (
        Compiler(source("nova", False), opt_ranges=False).build(True)
        + "\n#define CELL_BYTES 8\n"
    )
    apps["nova"] = app(d, "nova", base)
    for mask in range(1, 8):
        s = specialize(base, mask)
        apps[f"mask{mask}"] = app(d, f"mask{mask}", s)
    return apps


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, open("extra.csv", "w") as f:
        apps = build(Path(tmp))
        out = writer(f)
        cases = [
            ((n, s, w), model(n, s, w))
            for n in (0, 1, 7, 43, 201)
            for s in (0, 7, 293)
            for w in (0, 1, 7, 128)
        ]
        for n, w in [(200000, 1), (6000, 128)]:
            measure(out, "strings", apps, cases, n, w, 21)
