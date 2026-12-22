"""An independent consumer. Sum the last reading before each change of group."""

from functools import partial
from itertools import pairwise
from random import Random
from struct import iter_unpack, pack

from digit_cases import evaluate, program
import digit_time as before
from digit_time import db, direct, COMMON, ROUNDS
from interval_time import compile_variant, extra

RADICES = (2097152,)
TEST = (0, "!=", 0)
COORDS = (1,)
SOURCE = (db.HERE / "close.nova").read_text()
GENERATED = ("window", "forward")
MODES = (*COMMON, *(p + m for p in ("", "cl_") for m in ("c", "ir", *GENERATED)))
LOCAL = (
    ("ir", "window"),
    ("forward", "window"),
    ("c", "window"),
    ("ir", "forward"),
    ("ir", "ir"),
    ("window", "window"),
)
PAIRS = tuple((p + a, p + b) for p in ("", "cl_") for a, b in LOCAL) + tuple(
    (a, p + "window") for p in ("", "cl_") for a in COMMON
)
schedule = partial(direct.schedule, rounds=ROUNDS, pairs=PAIRS, links=("ld",))
data = direct.data


def driver_source():
    return db.driver().replace("direct_host.h", "close_host.h")


def setup(path, mode):
    kind = mode.removeprefix("cl_")
    ext = {"rust": "rs", "goose": "goose", "cpp": "cpp", "c": "c"}.get(kind, "nova")
    src = (db.HERE / ("close." + ext)).read_text()
    (path / ("work." + ext)).write_text(src)
    (path / "host.c").write_text(driver_source())
    return db.runtime.digest(src.encode())


def build(root, sanitize):
    assert SOURCE == program(RADICES, TEST, COORDS)
    changed = SOURCE.replace("% 2097152", "% 2097151", 1)
    for variant in GENERATED:
        code, trace = compile_variant(changed, variant)
        assert trace["work"]["digits"] == {
            "reason": "same radix"
        } and code == before.baseline(changed)
    compiler = partial(
        before.emit,
        variants=GENERATED,
        compiler=compile_variant,
        text=SOURCE,
        radices=RADICES,
    )
    return db.build(
        root, sanitize, variants=MODES, setup=setup, emit=compiler, abi=before.abi
    )


def model(raw):
    last = [x[1] for x, y in pairwise(iter_unpack("<ii", raw)) if x[0] != y[0]]
    return (len(last), sum(last), 0), raw


def diagnostic():
    for n in (1024, 1025, 1026, 4097, data.LIMIT):
        for label, make in (
            ("single", lambda i: (int(i != 0), -1)),
            ("empty", lambda i: (0, i)),
            ("cancel", lambda i: (i, -17 if i == 0 else (1 if i % 2 else -1))),
            ("zero", lambda i: (i, 0)),
            ("high", lambda i: (i, 2**31 - 1)),
            ("low", lambda i: (i, -(2**31))),
        ):
            yield label, b"".join(pack("<ii", *make(i)) for i in range(n))


def verify(root, paths, immutable):
    path = root / "extra"
    for label, raw in diagnostic():
        path.write_bytes(raw)
        answer = model(raw)
        if label == "single":
            assert answer[0] == (1, -1, 0)
        data.check(paths, path, "bin", answer, immutable=immutable, raw=raw)


def samples(root, paths, *, immutable):
    for n in (4096, data.LIMIT):
        for fraction in (1, 4, 7, None):
            rng = Random(12900 + n)
            group = 0
            rows = bytearray()
            for i in range(n):
                toss = rng.randrange(8)
                if i and (toss < fraction if fraction else i % 4 == 0):
                    group += 1
                rows.extend(pack("<ii", group, rng.getrandbits(32) - 2**31))
            raw = bytes(rows)
            sums, state = model(raw)
            assert sums[0] == group
            for fmt in data.FORMATS:
                key = f"{n}-{fraction or 'regular'}.{fmt}"
                path = root / key
                path.write_bytes(data.encode(raw, fmt))
                data.check(
                    paths, path, fmt, (sums, state), immutable=immutable, raw=raw
                )
                yield dict(
                    key=key,
                    n=n,
                    fmt=fmt,
                    size=path.stat().st_size,
                    sha256=data.digest(path),
                    count=sums[0],
                    time_sum=sums[1],
                    value_sum=0,
                )


def main():
    archive = "close19"
    oracle = partial(evaluate, radices=RADICES, test=TEST, coords=COORDS)
    check = partial(
        before.check_digits,
        header_file="close.h",
        count=1,
        oracle=oracle,
        extra=(raw for _, raw in diagnostic()),
    )
    run = partial(
        direct.run,
        builder=build,
        modes=MODES,
        immutable=MODES,
        rounds=ROUNDS,
        orderings=schedule,
        archive=archive,
        sample_source=samples,
        check_inputs=check,
        reference=model,
        extra_cases=verify,
        driver_source=driver_source,
    )
    report = partial(
        before.report,
        stress=False,
        modes=MODES,
        variants=("window",),
        target=0.95,
        additional=lambda groups, p, mode, stress: extra(groups, p, mode, True),
    )
    direct.main(run, report, (2015291, 2015292), schedule, ROUNDS, archive)


if __name__ == "__main__":
    main()
