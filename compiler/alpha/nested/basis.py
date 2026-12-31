"""Reconcile the first owner group with the two-array profile and row 90."""
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from replay import dc, HERE
from reset_count_replay import inputs
from series_replay import batch, encoded


def audit(owner, candidate, root):
    live = iter(dc.inputs(10000, None))
    # inputs patches emit_check.program until exhausted. Never interleave
    # its generator with the live producer.
    archived = iter(list(inputs(0)))
    digests = [sha256() for _ in range(3)]
    passed = [0, 0, 0]
    changes = []
    n = 0
    while group := list(islice(live, 16)):
        paths = [root/str(i) for i in range(len(group))]
        for path, text in zip(paths, group, strict=True):
            path.write_bytes(text.encode())
        rows = batch([owner/"check-series"], root, paths, brief=True)
        for text, row in zip(group, rows, strict=True):
            raw = text.encode()
            old = next(archived).encode()
            if old != raw:
                changes.append(n)
            answer = json.loads(row)
            rc, msg = answer["status"], answer["error"]
            err = (json.dumps(msg, separators=(",", ":"))+"\n").encode() if msg else b""
            assert rc in (0, 2) and row == encoded(rc, err)
            if n in (85, 90):
                assert rc == 0
                for src in dict.fromkeys((raw, old)):
                    result = dc.invoke(owner/"emit", src, dc.FLAG)
                    assert result[0] == 0 and result[1] and not result[2]
                    assert result == dc.invoke(candidate/"emit", src, dc.FLAG)
                    print(n, len(src), sha256(src).hexdigest(), sha256(result[1]).hexdigest())
                if n == 85:
                    assert sha256(raw).hexdigest() == "3bdf9300c45cc338556ac30747aba8d823e50873e4528e15aa2bcc0964546e1e"
            for j, src in enumerate((raw, old, old)):
                status, error = rc, err
                # Reconstruct the prior decision at the only changed admission
                # recorded in pair-results/counter.txt for this group.
                if j == 2 and n == 85:
                    status = 2
                    error = b'{"code":"B4_PROFILE","reason":"body","pos":"1:4","span":[3,6]}\n'
                digests[j].update(sha256(src).digest()+bytes([status])+sha256(error).digest())
                passed[j] += not status
            n += 1
    assert next(archived, None) is None and changes == [90]
    assert n == 31155 and passed == [852, 852, 851]
    prior = (HERE / "diagnostic-results/owner-replay.txt").read_text().splitlines()[0].split()
    pair = (HERE / "pair-results/counter.txt").read_text().splitlines()[1].split()
    assert pair[:7] == "group 0 31155 851 852 1 decisions".split()
    assert digests[1].hexdigest() == pair[8]
    assert digests[2].hexdigest() == prior[-1] == pair[7]
    for label, h, count in zip(("live", "frozen", "reconstructed"), digests, passed, strict=True):
        print(label, n, count, h.hexdigest())


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS basis.py OWNER_WITH_SERIES WIDE")
    with TemporaryDirectory() as work:
        audit(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(work))
