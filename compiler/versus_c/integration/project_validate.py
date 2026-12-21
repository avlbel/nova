"""Test guarded reordering, including the path taken before the first trap."""

import argparse
from collections import Counter
from pathlib import Path
import tempfile

from field_validate import programs, validate, build, source, TASKS
from projectpass import generate

SUFFIX = {"page", "telemetry", "shelf", "clock"}


def selected(key, caps):
    inputs = {"clock": 2, "shelf": 1, "telemetry": 4}.get(key, 3)
    m, n = caps[0], caps[inputs]
    return (
        (m <= n if key in SUFFIX else m == n)
        and min(caps[1:inputs] or [m]) >= m
        and min(caps[inputs + 1 :]) >= n
    )


def record_path(code, harness):
    # The last map words are outside every array. A marker remains
    # observable even when normal code subsequently calls abort().
    init = "if(data==MAP_FAILED) return 4;"
    fast = " *restrict nova_rows = "
    assert harness.count(init) == code.count(fast) == 1
    harness = harness.replace(init, init + "\nmarker=data+bytes/sizeof(size_t)-3;")
    start = code.index(fast)
    head, tail = code[:start], code[start:]
    guard = head.rindex("\nif (")
    before = head.index("\n", guard + 1)
    code = (
        head[:guard]
        + "\n*marker=2;"
        + head[guard:before]
        + "\n*marker=1;"
        + head[before:]
        + tail
    )
    return "#include <stddef.h>\nstatic size_t *marker;\n" + code + "\n" + harness


def run(args, emit):
    stats = Counter()
    paths = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        for key, text, count, harness, data in programs(args.bits):

            def marked(task, changed, top):
                for action, rows, caps, marker, want, stop in data(task, changed, top):
                    if action == "P":
                        good = selected(task, caps)
                        want[-3] = 1 if good else 2
                        paths["hot" if good else "fallback"] += 1
                        if stop:
                            assert not good
                            paths["fallback_trap"] += 1
                    yield action, rows, caps, marker, want, stop

            for changed in (False, True) if key in TASKS else (False,):
                code = emit(source(key, True) if changed else text, count)
                for program, fixtures in (
                    (code + "\n" + harness, data),
                    (record_path(code, harness), marked),
                ):
                    build(program, exe, args)
                    stats.update(
                        validate.exercise(
                            key, changed, exe, args.bits, args.runner, fixtures
                        )
                    )
                    stats["builds"] += 1
    assert min(paths.values()) > 0
    print(args.bits, dict(stats), dict(paths), flush=True)


def isolated(text, count):
    c, plans = generate(text)
    assert len(plans) == 1 and len(next(iter(plans.values()))["reads"]) == count
    return c.build(True)


def main(emit=isolated):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--bits", type=int, choices=(32, 64), default=64)
    parser.add_argument("--runner", default="")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    run(args, emit)


if __name__ == "__main__":
    main()
