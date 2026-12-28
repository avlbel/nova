"""Reissue the experimental compiler, test byte limits and both error channels."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import tempfile

import driver_check as dc
from native_check import check
import owner_compare
import counter_compare


def samples():
    for guard in ("b", "!b", "b && v > 0", "b || 4 / v > 0"):
        for left, right in (("x+1", "0"), ("0", "x+1")):
            yield ("fn f(b:bool,v:usize)->usize{\nvar x=v\nif " + guard +
                   " {x=" + left + "}else{x=" + right + "}\nreturn x}").encode()


def compare(root, initial, reset):
    # The first seed predates the new pass. The second can apply it to itself.
    kits = list(owner_compare.build(root, (initial,reset), "reset_count"))
    assert (reset/"SHA256SUMS").read_bytes() == (root/"clang-clang/SHA256SUMS").read_bytes()
    source = root/"source"
    size = (source/"generator.nova").stat().st_size
    print("generator input", size, "spare", 131072-size)
    for kit in kits:
        owner_compare.limits(kit)
        for raw in samples():
            exe = kit/"emit"
            valid = dc.invoke(exe, raw, dc.FLAG)
            sites = list(re.finditer(rb"^v[0-9]+=nv_unsigned\(t[0-9]+\?", valid[1], re.M))
            assert valid[0] == 0 and len(sites) == 1
            n = len(valid[1])
            assert dc.invoke(exe, raw, dc.FLAG, str(n)) == valid
            begin = sites[0].start()
            for cap in (0, begin+3, begin+17, n-1):
                assert dc.refusal(exe, raw, str(cap))["code"] == "B4_EMIT"
    corpus = [*samples(), *(text.encode() for _,text,_ in counter_compare.examples()),
              *(text.encode() for _,text,_ in owner_compare.examples()),
              (source/"generator.nova").read_bytes(), (source/"check.nova").read_bytes()]
    accepted = 0
    digest = sha256()
    for raw in corpus:
        first = dc.invoke(initial/"emit", raw, dc.FLAG)
        expected = dc.invoke(reset/"emit", raw, dc.FLAG)
        assert (first[0], first[2]) == (expected[0], expected[2])
        for kit in kits:
            assert dc.invoke(kit/"emit", raw, dc.FLAG) == expected
            assert check(kit/"check",raw) == (expected[0],expected[2])
        accepted += expected[0] == 0
        for data in (raw,expected[1],expected[2]):
            digest.update(sha256(data).digest())
    print("same",len(kits),len(corpus),"accepted",accepted,digest.hexdigest())


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("owner_gcc", type=Path)
    p.add_argument("reset_clang", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        compare(Path(work), args.owner_gcc.resolve(), args.reset_clang.resolve())
