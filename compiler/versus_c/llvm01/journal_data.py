"""One log in two encodings, including an independent complete state check."""

from array import array
from itertools import pairwise
from struct import iter_unpack, pack
import subprocess as sp

from journal_build import app, digest

LIMIT = 262144
FORMATS = ("bin", "tsv")


def model(raw):
    rows = list(iter_unpack("<ii", raw))
    kept = [row for row, nxt in pairwise(rows) if row[0] > nxt[0]]
    sums = len(kept), sum(x for x, _ in kept), sum(y for _, y in kept)
    state = b"".join(pack("<ii", *row) for row in kept) + raw[len(kept) * 8 :]
    return sums, state


def encode(raw, fmt):
    if fmt == "bin":
        return raw
    assert fmt == "tsv"
    return "".join(
        f"{time}\t{value}\n" for time, value in iter_unpack("<ii", raw)
    ).encode()


def check(paths, path, fmt, answer=None, status=0, *, immutable=(), raw=None):
    for (mode, _), exe in paths.items():
        p = sp.run([exe, fmt, path, "dump"], capture_output=True, timeout=10)
        assert p.returncode == status and not p.stderr, (
            exe,
            fmt,
            p.returncode,
            p.stderr[:300],
        )
        if status:
            assert not p.stdout
        else:
            line, data = p.stdout.split(b"\n", 1)
            n, x, y, ns = map(int, line.split())
            sums, state = answer
            assert (
                (n, x, y) == sums
                and data == (raw if mode in immutable else state)
                and ns > 0
            ), (exe, fmt, n, x, y)


def validate(root, paths, *, immutable=(), reference=model):
    f = root / "probe"
    check(paths, f, "bin", status=3)
    for rows in app.boundaries():
        raw = rows.tobytes()
        expected = reference(raw)
        for fmt in FORMATS:
            f.write_bytes(encode(raw, fmt))
            check(paths, f, fmt, expected, immutable=immutable, raw=raw)
    for fmt, raw, status in (
        ("bin", bytes(7), 4),
        ("bin", bytes(8 * LIMIT + 1), 6),
        ("tsv", b"1\t-2", 4),
        ("tsv", b"1\t2\n-\t0\n", 4),
        ("tsv", b"1\0\t0\n", 4),
        ("tsv", b"1\t-2147483649\n", 5),
        ("tsv", b"2147483648\tX\n", 5),
        ("tsv", b"X\t2147483648\n", 4),
        ("tsv", b"0\t0\n" * LIMIT + b"x", 6),
        ("tsv", bytes(32 * LIMIT + 1), 6),
    ):
        f.write_bytes(raw)
        check(paths, f, fmt, status=status)


def samples(root, paths, *, immutable=()):
    for n in (4096, LIMIT):
        for fraction in (1, 4, 7):
            for order, rows, out in app.inputs("rollback", n, fraction):
                if order != "random" and (order != "regular" or fraction != 4):
                    continue
                raw = rows.tobytes()
                sums, state = model(raw)
                assert array("Q", [sums[0]]).tobytes() + state == out.tobytes()
                for fmt in FORMATS:
                    key = f"{n}-{fraction}-{order}.{fmt}"
                    path = root / key
                    path.write_bytes(encode(raw, fmt))
                    check(paths, path, fmt, (sums, state), immutable=immutable, raw=raw)
                    yield dict(
                        key=key,
                        n=n,
                        fraction=fraction,
                        order=order,
                        fmt=fmt,
                        size=path.stat().st_size,
                        sha256=digest(path),
                        count=sums[0],
                        time_sum=sums[1],
                        value_sum=sums[2],
                    )
