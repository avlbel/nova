"""Cross different functions on the same buffers, reverse their link order."""

import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records import layout, within
from versus_c.records.within import (
    Block,
    Repeat,
    Study,
    HERE,
    TAGS,
    ORDERS,
    MODES,
    Case,
    intervals,
    compare,
    read,
    band,
    direction,
    digest,
)
from versus_c.records.shape import shape
from versus_c.residue.kernels import FLAGS, SAN, disassembly

ROOT = HERE / "linked"
LINKS = {"csd": MODES, "dsc": MODES[::-1]}
GAPS = "018"
CONTRASTS = ("cc", "ss", "dd", "cd", "sd")
PAIRS = tuple(
    (link + a + g, link + b + g) for link in LINKS for g in GAPS for a, b in CONTRASTS
)


def driver():
    # Keep allocation, warming, marker checks and timing identical to within.
    head = layout.DRIVER.read_text().split("int main(")[0]
    interval = (HERE / "within_driver.c").read_text()
    for old, new in (
        ("if (argc==3) return single(argc,argv);", ""),
        (
            'if (strlen(point)!=2 || !strchr("018",point[0]) ||',
            "if (strlen(point)!=2 ||",
        ),
        (
            "size_t n = len/3,",
            "Kernel k=select_kernel(point[0]);\n    size_t n = len/3,",
        ),
        ("src+PAD+(point[0]-'0')", "src+PAD"),
        ("(uintptr_t)a % PAGE != (size_t)(point[0]-'0')*8", "(uintptr_t)a % PAGE"),
        ("if (!prepare) abort();", ""),
        ("prepare(len,a,out);", "k.init(len,a,out);"),
    ):
        assert interval.count(old) == 1, old
        interval = interval.replace(old, new)
    assert interval.count("batch(len,a,out,stride)") == 2
    interval = interval.replace("batch(len,a,out,stride)", "k.run(len,a,out,stride)")
    return (head + (HERE / "linked_driver.c").read_text() + interval).encode()


def text_section(path):
    out = path.with_suffix(".bin")
    sp.run(["objcopy", "-O", "binary", "-j", ".text", path, out], check=True)
    return out.read_bytes()


def rename(path, mode):
    source = path / "work.o"
    target = path / (mode + ".o")
    # Clang ASan gives work.c's local string groups the same signatures
    # across objects. Disambiguate them, keeping the runtime globals shared.
    symbols = sp.check_output(["nm", "--defined-only", source], text=True)
    syms = {
        name
        for _, kind, name in (r.split() for r in symbols.splitlines())
        if kind == "T" or (kind == "n" and name.startswith(".str."))
    }
    assert {"batch", "prepare"} <= syms
    pairs = {k: mode + "_" + k for k in sorted(syms)}
    args = [f"--redefine-sym={a}={b}" for a, b in pairs.items()]
    sp.run(["objcopy", *args, source, target], check=True)
    assert text_section(source) == text_section(target)
    return target, pairs


def verify_link(path, order, originals, symbols, rows, link, sanitize):
    exe = path / "app"
    binary = digest(exe.read_bytes())
    addresses = []
    for mode in order:
        symbol = mode + "_batch"
        body = disassembly(exe, symbol)
        address = int(body.split(":", 1)[0].strip(), 16)
        addresses.append(address)
        plain = body
        for before, after in symbols[mode].items():
            plain = plain.replace("<" + after, "<" + before)
        if not sanitize:
            assert shape(plain) == shape(disassembly(originals[mode], "batch")), mode
        rows[mode].update(
            {
                link + "_binary": binary,
                link + "_size": exe.stat().st_size,
                link + "_address": address,
                link + "_asm": digest(body.encode()),
            }
        )
    assert addresses == sorted(set(addresses)), addresses


class Linked(Repeat):
    def prepare(self, tmp, sanitize=False, inspect=False):
        ref = within.suite()
        paths, builds = Study.prepare(ref, tmp, sanitize)
        previous = read(HERE / "within" / "builds.csv")
        records = {}
        for old, row in zip(previous, builds, strict=True):
            k = row["case"], row["tool"], row["mode"]
            fields = ("case", "tool", "mode", "source", "payload")
            if not sanitize:
                fields += ("binary", "assembly")
            assert all(old[i] == row[i] for i in fields), k
            records[k] = row
        code = tmp / "linked.c"
        code.write_bytes(self.driver_bytes)
        result = {}
        tested = 0
        for case, config in self.cases.items():
            for tool in ("gcc", "clang"):
                cc = "cc" if tool == "gcc" else tool
                flags = FLAGS + (SAN if sanitize else [])
                if sanitize and tool == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    flags = flags + ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
                driver_o = tmp / f"{case}_{tool}.o"
                sp.run([cc, *flags, "-std=c11", "-c", code, "-o", driver_o], check=True)
                origins = {m: paths[case, tool, m] for m in MODES}
                rows = {m: records[case, tool, m] for m in MODES}
                objects, names = {}, {}
                for m, app in origins.items():
                    objects[m], names[m] = rename(app.parent, m)
                    rows[m]["object"] = digest(objects[m].read_bytes())
                for link, order in LINKS.items():
                    folder = tmp / f"{case}_{tool}_{link}"
                    folder.mkdir()
                    exe = folder / "app"
                    result[case, tool, link] = exe
                    sp.run(
                        [cc, *flags, driver_o, *(objects[m] for m in order), "-o", exe],
                        check=True,
                    )
                    verify_link(folder, order, origins, names, rows, link, sanitize)
                    if inspect:
                        for m in order:
                            print(case, tool, link, m, disassembly(exe, m + "_batch"))
                    extra = [
                        layout.batch(
                            [(2**64 - 1, 257, 2**64 - 1)] * n, k, case == "page_edit"
                        )
                        for n, k in (
                            (0, 0),
                            (1, 0),
                            (1, 1),
                            (17, 1),
                            (17, 16),
                            (10922, 5461),
                        )
                    ]
                    checks = extra + [(xs, ys) for xs, ys, _ in config.samples.values()]
                    for g in GAPS:
                        for a, b in ("cc", "ss", "dd", "cd", "dc", "sd", "ds"):
                            for xs, ys in checks:
                                intervals(exe, xs, ys, 2, a + g, b + g)
                                tested += 1
                assert all(r["csd_binary"] != r["dsc_binary"] for r in rows.values())
        print("linked", len(result), "checked pairs", tested, flush=True)
        return result, builds

    def report(self, root):
        report(self, root)


def suite():
    cases = {
        key: Case(c.kernels, c.samples, PAIRS, c.verify)
        for key, c in within.suite().cases.items()
    }
    return Linked(cases, 201270, 32, driver())


def match(study):
    study.replay(ROOT)
    with tempfile.TemporaryDirectory() as work:
        _, builds = study.prepare(Path(work))
        for row, new in zip(read(ROOT / "builds.csv"), builds, strict=True):
            assert list(row) == list(new)
            assert all(row[k] == str(v) for k, v in new.items() if k != "ns"), row
    print(
        "identical",
        len(builds),
        "objects and",
        len(builds) * len(LINKS) // len(MODES),
        "linked programs",
    )


def scatter(rows):
    inside = []
    across = []
    for r in rows:
        a, b, c, d = r.first, r.second, r.third, r.fourth
        inside.extend(r.changes())
        across.extend((a / c, d / b) if r.flip else (b / d, c / a))

    def rel(values):
        center = median(values)
        return median(abs(x - center) for x in values) / center

    return rel(inside), rel(across)


def report(study, root):
    groups = study.replay(root)
    assert read(root / "inputs.csv") == read(HERE / "within" / "inputs.csv")
    blocks = {}
    peak = 0
    for row in read(root / "timing.csv"):
        key = tuple(row[k] for k in ("case", "tool", "order", "a", "b"))
        entries = blocks.setdefault(key, [])
        x, y, flip, p, q = groups[key][len(entries)]
        z, w, r = map(int, (row["ns_b2"], row["ns_a2"], row["peak2"]))
        assert p == q and min(z, w, r) > 0
        peak = max(peak, p, r)
        if flip:
            x, y, z, w = y, x, w, z
        entries.append(Block(x, y, z, w, flip))
    print("blocks", sum(map(len, blocks.values())), "peak KiB", peak)
    previous = layout.suite().replay(HERE / "layout")
    controls = []
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for tag in TAGS:
                for gap in GAPS:
                    for a, b in CONTRASTS:
                        for link in LINKS:
                            name = (case, tool, f"1024-{tag}")
                            data = [
                                blocks[
                                    case,
                                    tool,
                                    name[-1] + "-" + o,
                                    link + a + gap,
                                    link + b + gap,
                                ]
                                for o in ORDERS
                            ]
                            q, sub = compare(data)
                            trend = direction((q, sub, peak))
                            spreads = [scatter(rows) for rows in data]
                            better = all(y >= 0.10 and x <= y / 2 for x, y in spreads)
                            if a == b:
                                controls.extend(q)
                            passed = max(q) <= 1.10 and peak <= 32768
                            print(
                                "pair",
                                case,
                                tool,
                                tag,
                                gap,
                                a + b,
                                link,
                                band(q),
                                band(sub),
                                trend,
                                passed,
                                better,
                                *(f"{100 * x:.2f}/{100 * y:.2f}" for x, y in spreads),
                            )
                        if a != b:
                            old = layout.measure(
                                previous,
                                *name,
                                ("c" if a == "c" else "shared") + "0" + gap,
                                "direct0" + gap,
                            )
                            print(
                                "prior",
                                case,
                                tool,
                                tag,
                                gap,
                                a + b,
                                band(old[0]),
                                direction(old),
                                max(old[0]) <= 1.10,
                            )
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    study = suite()
    if "--match" in sys.argv:
        match(study)
    elif "--verdict" in sys.argv:
        report(study, ROOT)
    else:
        study.cli(ROOT)
