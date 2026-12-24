"""Inputs, external measurement and independent peak-RSS runs."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter_ns

import guard_time
import node_study
import series_check as check

KEYS = check.KEYS
VARIANTS = ("single", "batch", "collect")
GROUPS = {
    "one": ("check", ("small",)),
    "two": ("check", ("small", "early")),
    "six": ("check", guard_time.SIX),
    "info": ("inspect", ("small", "early", "small", "entity", "bind1", "bind2")),
    "stress": ("check", ("emit",) * 16),
}
TIMED = tuple(GROUPS)[:-1]
MARK = b"series-peak-kib:"
RSS = """
    with open("/proc/self/status") as status_file:
        high = next(line.split()[1] for line in status_file if line.startswith("VmHWM:"))
    print("series-peak-kib:" + high, file=sys.stderr)
"""
COLLECT = """
        import gc
        gc.collect()
"""


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def sources():
    data = guard_time.inputs()
    return {name: data[name] for name in sorted({s for _, texts in GROUPS.values() for s in texts})}


def scripts(folder, peak):
    def change(source, old, new):
        assert source.count(old) == 1
        return source.replace(old, new)

    def update(name, text):
        (folder / name).write_text(text)

    # These are private copies. Preserve the command's stack depth.
    current = (folder / check.SCRIPT).read_text()
    if not current.endswith(COLLECT):
        raise ValueError("review changed collection policy")
    source = current.removesuffix(COLLECT)
    update(check.SCRIPT, source)
    update("collect.py", current)
    if peak:
        cli = folder / "nova01.py"
        update(cli.name, change(cli.read_text(), "    sys.exit(main())",
                                "    result = main()" + RSS + "    sys.exit(result)"))
        update(check.SCRIPT, source + RSS)
        update("collect.py", source + COLLECT + RSS)


def prepare(root, peak):
    assert os.environ.get("PYTHONHASHSEED") == "0" and os.sched_getaffinity(0) == {0}
    envs = check.install(root)
    texts = sources()
    inputs = {}
    builds = {}
    for key in KEYS:
        folder = root / key
        scripts(folder, peak)
        builds[key] = node_study.hashes(folder)
        for name, data in texts.items():
            (folder / name).write_bytes(data)
            inputs[name] = sha256(data).hexdigest()
    return envs, inputs, builds


def measure(folder, env, group, variant, peak, ref):
    mode, names = GROUPS[group]
    args = [check.single(mode, name) for name in names] if variant == "single" else [
        [check.SCRIPT if variant == "batch" else "collect.py", mode, *names]
    ]
    rows, rss, size = [], [], 0
    start = perf_counter_ns()
    for arg in args:
        p = check.invoke(folder, env, arg)
        err = p.stderr
        if peak:
            err, mark, number = err.rpartition(MARK)
            assert mark and int(number) > 0 and number == str(int(number)).encode() + b"\n"
            rss.append(int(number))
        size += len(p.stdout) + len(err)
        if variant != "single":
            assert p.returncode == 0 and not err, err[-300:]
            rows.extend(check.parse(p.stdout))
        else:
            assert p.returncode in (0, 1)
            rows.append(dict(source=arg[-1], status=p.returncode, stdout=p.stdout.decode(),
                             stderr=err.decode()))
    if ref is not None:
        assert rows == ref, (folder.name, group, variant)
    end = perf_counter_ns()
    assert tuple(row["source"] for row in rows) == names
    return rows, end - start, size, rss


def warm(root, envs, groups, variants, peak):
    refs, sizes = {}, {}
    for group in groups:
        sizes[group] = {}
        for key in KEYS:
            for variant in variants:
                rows, _, size, _ = measure(root / key, envs[key], group, variant, peak, refs.get(group))
                if group not in refs:
                    refs[group] = rows
                    for row in rows:
                        if row["source"] == "early":
                            assert row["status"] == 1 and json.loads(row["stderr"])["code"] == "E_SYNTAX"
                        else:
                            assert not row["status"] and not row["stderr"]
                            assert bool(row["stdout"]) == (group == "info")
                assert size == sizes[group].setdefault(variant, size)
    return refs, sizes


def memory(root, dest):
    assert not dest.exists()
    envs, inputs, builds = prepare(root, True)
    variants = VARIANTS[:2]
    refs, sizes = warm(root, envs, GROUPS, variants, True)
    peaks = {g: {k: {} for k in KEYS} for g in GROUPS}

    def observe(options):
        for group in GROUPS:
            for key in KEYS:
                for variant in options:
                    values = peaks[group][key][variant] = []
                    for _ in range(3):
                        rows, _, n, rss = measure(root / key, envs[key], group, variant, True, refs[group])
                        assert n == sizes[group][variant]
                        values.append(rss)
                    print(group, key, variant, [max(r) for r in values], flush=True)

    observe(variants)
    if any(v > 1.25 for _, _, v in ratios(peaks, "batch")):
        extra, more = warm(root, envs, GROUPS, ("collect",), True)
        assert extra == refs
        for g in GROUPS:
            sizes[g].update(more[g])
        observe(("collect",))
    with dest.open("x") as f:
        json.dump(dict(inputs=inputs, builds=builds, peaks=peaks, sizes=sizes,
                       responses={g: digest(v) for g, v in refs.items()}), f, indent=2)
        f.write("\n")


def ratios(peaks, variant):
    from statistics import median
    for group in GROUPS:
        for key in KEYS:
            values = peaks[group][key]
            a, b = [median(max(r) for r in values[v]) for v in ("single", variant)]
            yield group, key, b / a


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--memory", type=Path, required=True)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        memory(Path(work), args.memory)
