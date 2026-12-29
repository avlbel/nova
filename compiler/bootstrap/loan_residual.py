"""Preserve all still distinct B4_BORROW vs E_BORROW coordinates in the sample."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from array_front import Compiler, Error, position
from array_front_search import programs
from loan_search import series


def validate(raw, diagnostic):
    assert diagnostic["code"] == "B4_BORROW" and diagnostic["reason"] == "overlap"
    start, end = diagnostic["span"]
    # All conflicted tokens in the frozen sample have one ASCII character.
    assert 0 <= start < end <= len(raw) and end == start + 1
    assert raw[start:end] in b"xyz&(!-"
    assert diagnostic["pos"] == position(raw.decode(), len(raw[:start].decode()))


def collect(old, new, root):
    rows = list(dict.fromkeys(programs()))
    counts = Counter()
    for start in range(0, len(rows), 16):
        batch = rows[start:start + 16]
        paths = [root / f"{j}.nova" for j in range(len(batch))]
        for path, raw in zip(paths, batch, strict=True):
            path.write_bytes(raw)
        first = series(old, paths)
        second = series(new, paths)
        for i, (raw, a, b) in enumerate(zip(batch, first, second, strict=True), start):
            if b"B4_BORROW" not in a:
                assert a == b
                continue
            x, y = json.loads(a), json.loads(b)
            validate(raw, x)
            validate(raw, y)
            source = raw.decode()
            try:
                Compiler(source).build(library=True)
            except Error as err:
                if err.code != "E_BORROW":
                    continue
                counts["total"] += 1
                if err.pos == y["pos"]:
                    counts["retained" if err.pos == x["pos"] else "corrected"] += 1
                    continue
                assert err.pos != x["pos"]
                nested = source.count(".remove") + source.count(".truncate") > 1
                counts["nested"] += nested
                counts["moved"] += a != b
                item = dict(index=i, nested=nested, code=err.code, pos=err.pos,
                            message=err.message, old=x, new=y, source=source)
                print(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            else:
                raise AssertionError(("false rejection", raw))
    assert counts == Counter(total=1001, retained=800, corrected=165, nested=27, moved=3)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("old", type=Path)
    args.add_argument("new", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        collect(options.old, options.new, Path(work))
