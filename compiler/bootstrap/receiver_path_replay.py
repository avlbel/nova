"""Check the frozen replay without any B4 binaries, including the independent corpus."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from array_front import Compiler, Error
from receiver_audit import samples, changed_token
from series_install import TAGS

HERE = Path(__file__).resolve().parent
ROOT = HERE / "receiver-path"


def builds():
    install = json.loads((HERE / "loan-install/matrix.json").read_text())
    refs = {tag: {} for tag in TAGS}
    base, matrix = (json.loads((ROOT / fn).read_text()) for fn in ("base.json", "matrix.json"))
    assert set(base) == set(matrix) == set(TAGS)
    files = ("emit", "check", "prefix.h", "c11.sh", "check-series")
    deltas = {}
    for tag in TAGS:
        assert len(base[tag]) == len(matrix[tag]) == 8
        ids = {}
        for e, c, p in product(range(2), repeat=3):
            mode = f"e{e}c{c}p{p}"
            a, b = base[tag][mode], matrix[tag][mode]
            keys = set(files) | {"SHA256SUMS", "check.nova", "generator.nova", "check.c", "generator.c"}
            assert set(a) == set(b) == keys
            for side, entry in zip("AB", (a, b), strict=True):
                manifest = "".join(f"{entry[f][1]}  {f}\n" for f in files).encode()
                assert entry["SHA256SUMS"] == [len(manifest), sha256(manifest).hexdigest()]
                for name, (size, digest) in entry.items():
                    assert type(size) is int and size > 0 and len(bytes.fromhex(digest)) == 32
                    if name.endswith(".nova"):
                        assert size <= 131072
                    if name != "SHA256SUMS":
                        phase = c if name.startswith("check") else e
                        key = (side, name, phase, p if name == "generator.nova" else 0)
                        assert ids.setdefault(key, digest) == digest
                if mode == "e0c0p0":
                    refs[tag][side] = {k: entry[k][1] for k in (*files, "SHA256SUMS")}
            options = ["--array-shrink", "--with-series"]
            for flag, on in (("--split-steps", e), ("--split-check", c), ("--pack-columns", p)):
                if on:
                    options.append(flag)
            [row] = [r for r in install if r["tag"] == tag and set(r["options"]) == set(options)]
            assert row["manifest"] == a["SHA256SUMS"][1] and row["emit"] == a["emit"][1]
            for k in ("prefix.h", "c11.sh"):
                assert a[k] == b[k]
            for k in sorted(keys):
                deltas.setdefault(k, []).append((b[k][0]-a[k][0], b[k][0]))
    return refs, deltas


def scores():
    obj = json.loads((ROOT / "result.json").read_text())
    seen = set()
    changed = 0
    assert set(obj) == {"mixed", "search", "independent"}
    for name, rows in samples():
        record = obj[name]
        counts = record["total"]
        assert not seen.intersection(raw for _, raw in rows)
        seen.update(raw for _, raw in rows)
        assert counts["cases"] == len(rows) == len({raw for _, raw in rows})
        assert counts["cases"] == sum(counts.get(k, 0) for k in ("ok", "B4_BORROW", "B4_PROFILE", "B4_CHECK"))
        assert counts["B4_BORROW"] == sum(v for k, v in counts.items() if k.startswith("E_"))
        assert len(set(record["hashes"])) == len(record["hashes"]) == 2
        assert counts["fixed"] == counts["after"] - counts["before"] == len(record["edits"])
        assert counts["after"] <= counts["E_BORROW"] <= counts["B4_BORROW"]
        assert all(len(bytes.fromhex(h)) == 32 for h in record["hashes"])
        keys = set()
        fixes = Counter()
        for i, old, new, start, end in record["edits"]:
            assert type(i) is int and 0 <= i < len(rows)
            key, raw = rows[i]
            fixes[key] += 1
            changed += 1
            assert i not in keys and old != new and 0 <= start < end <= len(raw)
            keys.add(i)
            assert changed_token(raw, start, end)
            try:
                Compiler(raw.decode()).build(library=True)
            except Error as err:
                assert err.code == "E_BORROW" and err.pos == new
            else:
                raise AssertionError(("expected E_BORROW", name, i))
            before = raw[:start].decode()
            assert new == f"{before.count(chr(10))+1}:{len(before)-before.rfind(chr(10))}"
        sizes = Counter(group for group, _ in rows)
        assert sizes.keys() == record["groups"].keys()
        for key, group in record["groups"].items():
            assert group["cases"] == sizes[key] and fixes[key] == group.get("fixed", 0)
        for k, n in counts.items():
            assert sum(r.get(k, 0) for r in record["groups"].values()) == n
        print(name, counts)
    assert len(seen) == 8817 and changed == 176
    print("different inputs", len(seen), "verified changes", changed)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    scores()
    for name, pairs in builds()[1].items():
        diff, size = zip(*pairs)
        print(name, min(diff), max(diff), max(size))
