"""Check static choices, byte-for-byte reconstruction and stack cleanup."""

import os
import random
import tempfile
from pathlib import Path

from experiment import HERE, PLANS, build, check, documents, prepare, run
from reader import UnsupportedReader, parse


def check_reader():
    src = (HERE / "readers.nova").read_text()
    assert {k: v.select() for k, v in PLANS.items()} == {
        "scan": "inline",
        "one": "offsets",
        "lookup": "offsets",
    }
    assert parse(src.replace("fn scan(", "fn renamed("))["renamed"] == PLANS["scan"]
    for before, after in [
        ("rows[i]", "rows[i+1]"),
        ("queries[j]", "queries[i]"),
        ("i + 1", "i + 2"),
        ("hash = digest", "i = digest"),
        ("digest(", "unknown("),
        ("Array<String>", "Array<usize>"),
        ("var i:", "var hash:"),
        ("return hash", "return 0"),
        ("return hash", "return"),
    ]:
        try:
            parse(src.replace(before, after, 1))
        except UnsupportedReader:
            continue
        raise AssertionError((before, after))


def fixtures():
    for _, _, rows in documents():
        yield rows
    rng = random.Random(632)
    symbols = ["я", "猫", "🌿", "\0", "\n", "e\u0301", "a"]
    for _ in range(32):
        yield [
            "".join(rng.choices(symbols, k=rng.randrange(160)))
            for _ in range(rng.randint(1, 80))
        ]
    yield [
        "a" * i for i in (0, 1, 127, 128, 129, 16383, 16384, 16385, 2**21 - 1, 2**21)
    ]
    yield ["x" * (8 * 1024**2 - 4)]


def verify():
    check_reader()
    os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with tempfile.TemporaryDirectory() as tmp:
        apps = build(Path(tmp), sanitize=True)
        check(apps)
        tests = 0
        for rows in fixtures():
            sizes = [len(row.encode()) for row in rows]
            expected = {
                "inline": sum(n + max(1, (n.bit_length() + 6) // 7) for n in sizes),
                "offsets": sum(sizes) + 4 * (len(sizes) + 1),
            }
            for plan in PLANS:
                case = prepare(
                    rows,
                    plan,
                    331,
                    [] if plan == "scan" else [len(rows) - 1, 0, len(rows) // 2],
                )
                for mode, app in apps.items():
                    result = run(app, case, 2)
                    assert result[1] == expected[mode]
                    tests += 1
        print(tests, "sanitized runs passed plus boundary checks")


if __name__ == "__main__":
    verify()
