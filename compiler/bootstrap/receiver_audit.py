"""Audit one pair of B4 --array-shrink --with-series installations, including rejections."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import re
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import Compiler, Error, SITES, position
from array_front_search import programs
from loan_mixed import PREFIX, cases as mixed, series
from loan_search import check_one
from receiver_other import cases as independent


def samples():
    yield "mixed", [(name, (PREFIX + body + "\r\n}").encode()) for name, body in mixed()]
    yield "search", [("random", raw) for raw in dict.fromkeys(programs())]
    cases = list(independent())
    assert sha256(b"".join(sha256(raw).digest() for _, raw in cases)).hexdigest() == (
        "c98f3fe1bd9b5e5f990a651959c516b62b857636c0bbdf2ffb160f9983439e18")
    yield "independent", cases


def site(raw, item):
    assert set(item) == {"code", "reason", "pos", "span"}
    assert item["code"] == "B4_BORROW" and item["reason"] == "overlap"
    start, stop = item["span"]
    assert type(start) is type(stop) is int and 0 <= start < stop <= len(raw)
    assert item["pos"] == position(raw.decode(), len(raw[:start].decode()))
    raw[start:stop].decode()
    return item["pos"]


def changed_token(raw, start, end):
    token = re.compile(rb"[A-Za-z_][A-Za-z_0-9]*|[&(]").match(raw, start)
    return token is not None and token.end() == end


def compare(name, raw, a, b, old, new, counts):
    counts["cases"] += 1
    if a == b"0\n":
        assert a == b, (raw, a, b)
        python = Compiler(raw.decode()).build(library=True).encode()
        body = check_one(old, raw, a)
        assert body == check_one(new, raw, b)
        if name == "search":
            assert SITES.findall(body) == SITES.findall(python) and SITES.findall(body)
        counts["ok"] += 1
        return body, None

    x = json.loads(a)
    counts[x["code"]] += 1
    if x["code"] != "B4_BORROW":
        assert a == b, (raw, a, b)
        return b"", None

    y = json.loads(b)
    first, last = site(raw, x), site(raw, y)
    try:
        Compiler(raw.decode()).build(library=True)
    except Error as err:
        code, pos = err.code, err.pos
    else:
        raise AssertionError(("false rejection", raw))
    counts[code] += 1
    if code == "E_BORROW":
        counts["before"] += first == pos
        counts["after"] += last == pos
    if a == b:
        return b"", None

    assert code == "E_BORROW" and first != pos and last == pos, (code, pos, a, b, raw)
    # This candidate moves only to an explicit borrow, an id or its length.
    start, end = y["span"]
    assert changed_token(raw, start, end), (raw, y)
    assert not check_one(old, raw, a) and not check_one(new, raw, b)
    counts["fixed"] += 1
    return b"", (first, last, start, end)


def audit(name, rows, old, new, work):
    assert len(rows) == len({raw for _, raw in rows})
    groups = {key: Counter() for key, _ in rows}
    digest = [sha256(), sha256()]
    edits = []
    for offset in range(0, len(rows), 16):
        batch = rows[offset:offset+16]
        paths = [work / f"{j}.nova" for j in range(len(batch))]
        for path, (_, raw) in zip(paths, batch, strict=True):
            path.write_bytes(raw)
        before, after = series(old, paths), series(new, paths)
        for i, ((key, raw), a, b) in enumerate(zip(batch, before, after, strict=True), offset):
            body, fixed = compare(name, raw, a, b, old, new, groups[key])
            if fixed:
                edits.append([i, *fixed])
            for h, row in zip(digest, (a, b), strict=True):
                for part in (raw, row, body):
                    h.update(sha256(part).digest())
    total = sum(groups.values(), Counter())
    assert total["before"] + total["fixed"] == total["after"]
    result = dict(total=total, groups=groups, edits=edits, hashes=[h.hexdigest() for h in digest])
    print(name, dict(sorted(total.items())), result["hashes"], flush=True)
    return result


def compare_kits(old, new):
    for kit in (old, new):
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
    for name in ("prefix.h", "c11.sh"):
        assert (old / name).read_bytes() == (new / name).read_bytes()
    with TemporaryDirectory() as work:
        result = {name: audit(name, rows, old, new, Path(work)) for name, rows in samples()}
    grid = result["mixed"]
    assert grid["hashes"][0] == "872bd3e77f3356eda6c36c302fc05ce901ff8b3b79a08e92cd653fdbebc2eaff"
    assert grid["total"]["cases"] == 637 and grid["total"]["before"] == 257
    assert grid["groups"]["method"]["E_BORROW"] == 198
    assert grid["groups"]["method"]["before"] == 36
    assert grid["groups"]["method"]["fixed"] >= 36
    assert not grid["groups"]["assign"]["fixed"] and not grid["groups"]["index"]["fixed"]
    for name, count in (("search", 7620), ("independent", 560)):
        assert result[name]["total"]["cases"] == count and result[name]["total"]["fixed"] > 0
    assert result == json.loads((Path(__file__).parent / "receiver-path/result.json").read_text())
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    data = compare_kits(args.old.resolve(), args.new.resolve())
    if args.save:
        with args.save.open("x") as out:
            out.write(json.dumps(data, sort_keys=True, indent=1) + "\n")
