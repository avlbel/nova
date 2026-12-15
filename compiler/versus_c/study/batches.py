"""Fresh and reused temporary arrays with the real compiler, no C rewriting."""

from bench import Path, app, tempfile, measure, writer
from scratch import builds, model, source, Compiler


def run(d, out):
    apps = builds(d)
    for reuse in (False, True):
        mode = "checked_reuse" if reuse else "checked_fresh"
        text = source("nova", reuse)
        optimized = Compiler(text, opt_ranges=True)
        fast = optimized.build(True).split("size_t fn_run(")[-1]
        assert optimized.info["run"]["reservations"] == {
            "ends": "8",
            "text": "(8 * (v_w + 3))",
        }
        assert fast.count("index_of(") == 3
        assert fast.count('"batch"') == 2
        code = Compiler(text).build(True)
        apps[mode] = app(d, mode, code + "\n#define CELL_BYTES 8\n")
    cases = [
        ((n, s, w), model(n, s, w))
        for n in (0, 1, 7, 43, 201)
        for s in (0, 7, 293)
        for w in (0, 1, 7, 128)
    ]
    for n, w in [(200000, 1), (6000, 128)]:
        measure(out, "lines", apps, cases, n, w, 31)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, open("batches.csv", "w") as f:
        run(Path(tmp), writer(f))
