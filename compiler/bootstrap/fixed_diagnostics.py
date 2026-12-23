"""Write expected replies before the Python seed is built. No generated code is run."""

from argparse import ArgumentParser
from collections import Counter
import json
from hashlib import sha256
from itertools import chain
from pathlib import Path

import borrow_site as bs
import driver_check as dc
from fixed_admission import matrix, edges
import verify as v


def location(src, pos):
    for start, end, line, col, kind in v.oracle(src):
        if pos == ("EOF" if kind == 2 else f"{line}:{col}"):
            return [start, end]
    raise ValueError(pos)


def examples():
    yield from dc.examples()
    for label, src in chain(matrix(), edges(), bs.additional()):
        pos = bs.reference(label, src)
        if label == "ok":
            yield src.encode(), "ok", None, None, None
        elif label == "E_BORROW":
            yield src.encode(), "B4_BORROW", "overlap", pos, location(src, pos)
        else:
            # Function names, not the sentinel index of an unsupported body.
            reason = "signature" if "->&" in src else "body"
            yield src.encode(), "B4_PROFILE", reason, "1:4", location(src, "1:4")
    for src in (
        "fn f(a:i32,a:i32){}",
        "fn f(x:Array<int[3..2]>){}\nfn g(",
        "fn f(x:Array<usize>=0){}",
        "fn f(){\r\n//🙂\rreturn 啊\n}",
        'fn f(){let x="🐍" @}',
        'fn f(){let x="\\uD800"}',
        "fn f(){return 1<2<3}",
        "fn f(//ignore\n",
        "fn f(){return 0\r\nfn g(){}",
        "fn f(){\x00}",
        "fn f(){if let x=none {}}\r\nfn g(",
        "fn f(a:int[0..18446744073709551616]){}",
    ):
        try:
            v.Parser(src).parse()
        except v.Error as err:
            yield (
                src.encode(),
                err.code,
                dc.messages(err.message),
                err.pos,
                location(src, err.pos),
            )
        else:
            raise AssertionError(src)


def prepare(folder):
    folder.mkdir()
    stats = Counter()
    digest = sha256()
    with (folder / "cases").open("x") as cases:
        for i, (raw, code, reason, pos, span) in enumerate(examples()):
            error = b""
            if code != "ok":
                error = (
                    json.dumps(
                        dict(code=code, reason=reason, pos=pos, span=span),
                        separators=(",", ":"),
                    )
                    + "\n"
                ).encode()
            (folder / f"{i}.nova").write_bytes(raw)
            (folder / f"{i}.json").write_bytes(error)
            digest.update(sha256(raw).digest() + sha256(error).digest())
            stats[code] += 1
            print(i, 0 if code == "ok" else 2, file=cases)
    print("diagnostics", sum(stats.values()), dict(stats), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    prepare(opt.parse_args().folder)
