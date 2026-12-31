"""Mechanical upper bound on the savings from the six A5 neighbor counters."""
import json

from play import ROOT, LAB, unit, digest
from send import command

LIB = (ROOT / "decimal.nova").read_bytes()
NAMES = ("03", "04", "07", "08", "09", "11")


def shorten(src):
    if LIB in src:
        assert src.count(LIB + b"\n") == 1
        return src.replace(LIB + b"\n", b"")
    # Keep the header, iteration and final LF byte-for-byte.
    start = src.index(b"\n", src.index(b"fn finish(")) + 1
    end = src.index(b"    out.push(10)", start)
    assert src[start:end].count(b"while ") == 2
    field = b"count" if b"s.count" in src[start:end] else b"n"
    return src[:start] + b"    decimal(s." + field + b", &mut out)\n" + src[end:]


def solutions():
    observed = [json.loads(row) for row in (LAB / "observed.jsonl").read_text().splitlines()]
    chosen = [r for r in observed if r["task"] == "N"]
    assert tuple(r["seat"] for r in chosen) == NAMES
    for s in chosen:
        seat = s["seat"]
        src = (LAB / "submissions" / (seat + "-1.nova")).read_bytes()
        assert digest(src) == s["final"] and s["commands"] == 2
        yield s, src, shorten(src)


def price():
    import tiktoken
    from play import HINT
    enc = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(enc.encode(s))
    print("library", len(LIB), tokens(LIB.decode()), "hint", tokens(HINT))
    cost = saved = 0
    for row, src, small in solutions():
        seat = row["seat"]
        orig, new = [tokens(command(seat, v.decode())) for v in (src, small)]
        cost += row["input"] + row["output"]
        saved += orig - new
        print(seat, orig, new, orig - new, digest(unit(small, True)))
    print("all", cost, "before hint and flag", saved, round(100 * saved / cost, 3))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    price()
