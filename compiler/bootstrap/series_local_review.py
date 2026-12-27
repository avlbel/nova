"""Audit position balance, times and memory gates without using the scheduler."""

from collections import Counter, defaultdict
import csv
from decimal import Decimal
from itertools import permutations, product
import json
from pathlib import Path
import sys

from series_cost_audit import middle


def review(folder, summary):
    meta = json.loads((folder / "manifest.json").read_text())
    large = {"p" + "".join(order): 4 for order in permutations("0123")}
    large["repeat"] = 16
    small = dict(small1=1, small16=16, mixed=16)
    tags = ("owner-gcc", "owner-clang", "counter-gcc", "counter-clang")
    roles = ("single", "series", "local", "local2")
    groups, pos, total = defaultdict(list), Counter(), 0
    with (folder / "raw.csv").open(newline="") as stream:
        samples = csv.DictReader(stream)
        for counts, n in [(large, 64), (small, 256)]:
            keys = set(product(counts, tags))
            forward = {}
            for r in range(n):
                left = keys.copy()
                for index in range(len(keys)):
                    block = {}
                    for place in range(4):
                        row = next(samples, None)
                        assert row
                        name, tag, role = row["name"], row["tag"], row["role"]
                        if place == 0:
                            pair = (name, tag)
                            assert pair in left
                            left.remove(pair)
                        assert pair == (name, tag) and role in roles and role not in block
                        pos[name, tag, role, place, r // 4] += 1
                        if r < n // 2:
                            forward[r, index, 3 - place] = name, tag, role
                        else:
                            assert forward[r - n // 2, index, place] == (name, tag, role)
                        duration = peak = 0
                        mode = "single" if role == "single" else "series"
                        if meta.get("installed") and role in ("local", "local2"):
                            mode = "brief"
                        for j in range(counts[name] if role == "single" else 1):
                            if j:
                                row = next(samples, None)
                            assert row and [row[k] for k in ("round", "name", "tag", "role", "index")] == [
                                str(r), name, tag, role, str(j)]
                            t, m = int(row["ns"]), int(row["rss_kib"])
                            assert t > 0 and m >= 0
                            code, out, err = meta["cases"][name][mode][j]
                            assert [int(row[k]) for k in ("status", "stdout", "stderr")] == [code, out[0], err[0]]
                            duration += t
                            peak = max(peak, m)
                            total += 1
                        block[role] = duration, peak
                    groups[pair].append(block)
                assert not left
        assert next(samples, None) is None
    assert total == 90880 and set(pos.values()) == {1}
    assert next(summary).split() == [meta["series"], meta["revision"]]
    assert len(next(summary).split()) == 16
    passed = True
    for name, tag in product({**small, **large}, tags):
        values = groups[name, tag]
        data = next(summary).split()
        assert data[:2] == [name, tag] and len(data) == 16
        expected = [middle([Decimal(b[k][0]) for b in values]) / 1000 for k in roles[:3]]
        def times(k):
            return [Decimal(b["local"][0]) / b[k][0] for b in values]
        a = times("single")
        by_order = [[], []]
        for b, t in zip(values, a, strict=True):
            keys = list(b)
            by_order[keys.index("single") > keys.index("local")].append(t)
        assert len(by_order[0]) == len(by_order[1]) == len(a) // 2
        ratios = [middle(a), *map(middle, by_order), middle(times("series")), middle(times("local2"))]
        for i, v in enumerate([*expected, *ratios]):
            assert abs(Decimal(data[2 + i]) - v) < Decimal("0.005001" if i < 3 else "0.000000050001")
        ms = [[b[k][1] for b in values if b[k][1]] for k in roles[:3]]
        peaks = []
        for vs in ms:
            vs.sort()
            peaks.append((vs[(len(vs)-1)//2] + vs[len(vs)//2]) / 2 if vs else None)
        assert data[10:15] == [*(f"{v:g}" if v else "-" for v in peaks),
                               str(min(ms[2], default="-")), str(max(ms[2], default="-"))]
        ok = ratios[3] * 10 <= 11
        if name in large:
            ok &= (all(len(v) == 64 for v in ms) and peaks[2] * 10 <= peaks[0] * 11
                   and peaks[2] * 20 <= peaks[1] * 17)
        else:
            ok &= ratios[0] * 5 < 4 and max(ratios[1:3]) * 20 < 17 and 95 <= ratios[4] * 100 <= 105
        assert data[-1] == ("info" if name == "small1" else "pass" if ok else "fail")
        if name != "small1":
            passed &= ok
    assert next(summary).split() == ["primary", str(passed)]
    print(meta["series"], "launches", total, "groups", len(groups), "primary", passed)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("use Python without -O and supply the folder")
    for d in ("first", "second"):
        review(Path(sys.argv[1]) / d, sys.stdin)
    assert next(sys.stdin).strip() == "matched manifests" and next(sys.stdin, None) is None
