"""Independent scalar count. Identical files, different predicate and no sums."""

import json
import os
from statistics import median
from struct import iter_unpack

import direct
import direct_build as db
from direct_report import pct, summarize
from select_trial import generate
from select_check import baseline

BASE = (db.HERE / "select_count.nova").read_text()
PLAIN = (
    BASE[: BASE.index("    var changes")]
    + """
    var n: usize = 0
    var i: usize = 0
    while i + 1 < events.len {
        if events[i].id != events[i+1].id { n = n + 1 }
        i = i + 1
    }
    return n
}
"""
)
C = """#include "direct.h"
size_t fn_work(Array_0_Item *a) {
    size_t n = 0;
    for (size_t i = 1; i < a->len; ++i)
        n += a->data[i-1].f_id != a->data[i].f_id;
    return n;
}
"""
CPP = """#define _Static_assert static_assert
#include "direct.h"
#undef _Static_assert
#include <span>
extern "C" size_t fn_work(Array_0_Item *a) {
    std::span<const S_Item> p(a->data,a->len);
    size_t n = 0;
    for (size_t i = 1; i < p.size(); ++i)
        n += p[i-1].f_id != p[i].f_id;
    return n;
}
"""
RUST = (
    (db.HERE / "direct.rs").read_text().split("#[no_mangle]")[0]
    + """
#[no_mangle]
pub unsafe extern "C" fn fn_work(a: &Array) -> usize {
    let rows = std::slice::from_raw_parts(a.data, a.len);
    rows.windows(2).filter(|p| p[0].id != p[1].id).count()
}
"""
)
GOOSE = """struct Item { id: i32, stock: i32 }
export fn apply(items: Item[:]) -> i64 {
    var n: i64 = 0;
    var i: i64 = 1;
    while i < items.len {
        if items[i-1].id != items[i].id { n += 1; }
        i += 1;
    }
    return n;
}
fn main() {}
"""
SOURCES = dict(
    c=C, cpp=CPP, rust=RUST, goose=GOOSE, stage=BASE, joined=BASE, nova=PLAIN
)
MODES = (*SOURCES, "cl_c", "cl_stage", "cl_joined", "cl_nova")
SEED = 2015221
ROUNDS = 32
ARCHIVE = "select_count19"
PAIRS = tuple(
    (prefix + a, prefix + b)
    for prefix in ("", "cl_")
    for a, b in (
        ("stage", "joined"),
        ("nova", "joined"),
        ("c", "joined"),
        ("stage", "stage"),
        ("joined", "joined"),
    )
) + tuple((p, "joined") for p in ("cpp", "rust", "goose"))
HOST = db.driver().replace("direct_host.h", "select_count.h")


def setup(path, mode, sources=SOURCES):
    (path / "host.c").write_text(HOST)
    kind = mode.removeprefix("cl_")
    ext = {"cpp": "cpp", "rust": "rs", "goose": "goose", "c": "c"}.get(kind, "nova")
    src = sources[kind]
    (path / ("work." + ext)).write_text(src)
    return db.runtime.digest(src.encode())


def emit(path, mode, flags, variant=None):
    kind = mode.removeprefix("cl_")
    if mode in ("goose", "rust", "cpp"):
        return db.module(path, mode, flags)
    if kind != "c":
        if kind == "joined":
            code, trace = generate(BASE, variant)
            assert trace["work"]["fused"]
        else:
            code = baseline(SOURCES[kind])
        (path / "work.c").write_text(code)
    cc = "clang" if mode != kind else "gcc"
    if cc == "clang" and db.SAN[0] in flags and os.getenv("CLANG_SAN_RESOURCE"):
        flags = [*flags, "-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    db.command(
        path, cc, *flags, "-std=c11", "-I", db.HERE, "-c", "work.c", "-o", "work.o"
    )


def schedule(inputs, seed):
    # All programs are validated with both linkers. Only system ld is timed.
    yield from direct.schedule(inputs, seed, ROUNDS, PAIRS, links=("ld",))


def model(raw):
    rows = list(iter_unpack("<ii", raw))
    n = sum(a[0] != b[0] for a, b in zip(rows, rows[1:]))
    return (n, 0, 0), raw


def verify(root, paths, reference=model):
    data = direct.data
    data.validate(root, paths, reference=reference)
    result = {}
    for s in data.samples(root, {}):
        path = root / s["key"]
        fmt = s["fmt"]
        raw = (root / (path.stem + ".bin")).read_bytes()
        answer = reference(raw)
        data.check(paths, path, fmt, answer)
        s.update(count=answer[0][0], time_sum=0, value_sum=0)
        result[s["key"]] = s
    old = db.runtime.read(db.HERE / "journal19/inputs.csv")
    assert [r["sha256"] for r in old] == [r["sha256"] for r in result.values()]
    return result


def run(
    args,
    root,
    folder,
    seed,
    *,
    modes=MODES,
    prepare=setup,
    compiler=emit,
    orderings=schedule,
    audit=None,
    reference=model,
    metadata=None,
):
    paths, builds, costs = db.build(
        root,
        args.sanitize,
        variants=modes,
        setup=prepare,
        emit=compiler,
        abi=lambda mode: "goose" if mode == "goose" else "c",
    )
    if audit and not args.sanitize:
        audit(args, paths, builds)
    inputs = verify(root, paths, reference)
    print(len(paths), "validated", flush=True)
    if args.sanitize:
        return
    assert len({r["host"] for r in builds if r["mode"] != "goose"}) == 1
    env = direct.journal.metadata(root)
    env.update(seed=seed, rounds=ROUNDS, driver=db.runtime.digest(HOST.encode()))
    if metadata is not None:
        env.update(metadata)
    if args.match:
        for name, rows in [("inputs", inputs.values()), ("builds", builds)]:
            assert [
                {k: str(v) for k, v in row.items()} for row in rows
            ] == db.runtime.read(folder / (name + ".csv"))
        assert json.loads((folder / "env.json").read_text()) == env
        print("matched")
    if args.new:
        folder.mkdir()
        (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        write = direct.journal.write
        write(folder, "builds", builds)
        write(folder, "costs", costs)
        write(folder, "inputs", inputs.values())
        write(folder, "timing", direct.measure(root, paths, inputs, seed, orderings))


def report(folder, schedule, seed, rounds):
    groups, builds, peaks = summarize(folder, schedule, seed, rounds, MODES)
    passed = True
    for p in ("", "cl_"):

        def against(ref):
            return groups["ld", 262144, "bin", (p + ref, p + "joined"), "full"]

        cells = against("stage")
        splits = [median(col) for col in zip(*cells)][:5]
        worst = max(r[0] for r in cells)
        direct_ratio = median(r[0] for r in against("nova"))
        size = int(builds[p + "joined", "ld"]["size"]) / int(
            builds[p + "stage", "ld"]["size"]
        )
        rss = peaks[p + "joined", "ld"]
        ok = (
            splits[0] <= 0.95
            and max(splits[1:]) < 1
            and worst <= 1.05
            and direct_ratio <= 1.1
            and 0 < rss <= 32768
            and size <= 1.20
        )
        print(
            p or "gcc",
            "gate",
            ok,
            "splits",
            list(map(pct, splits)),
            "worst",
            pct(worst),
            "direct",
            pct(direct_ratio),
            "size",
            pct(size),
            "rss",
            rss,
        )
        passed &= ok
    print("both passed", passed)


if __name__ == "__main__":
    direct.main(run, report, (SEED,), schedule, ROUNDS, ARCHIVE)
