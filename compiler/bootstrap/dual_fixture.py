"""Reproduce the change of one generator in the historical reset_count corpus."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from series_replay import HERE, batch, encoded
import driver_check
import reset_count_replay


def audit(kit, root):
    wanted = (HERE/"diagnostic-results/counter-replay.txt").read_text().splitlines()[0].split()[-1]
    digests = [sha256(),sha256()]
    accepted = [0,0]
    changes = []
    current = []
    for side in range(2):
        records = reset_count_replay.inputs(0) if side else driver_check.inputs(10000,None)
        n = 0
        while group := list(islice(records,16)):
            files = [root/str(i) for i in range(len(group))]
            for p, text in zip(files,group,strict=True):
                p.write_bytes(text.encode())
            rows = batch([kit/"check-series"],root,files,brief=True)
            for text,row in zip(group,rows,strict=True):
                raw = text.encode()
                answer = json.loads(row)
                status, msg = answer["status"],answer["error"]
                err = (json.dumps(msg,separators=(",",":"))+"\n").encode() if msg else b""
                assert row == encoded(status,err)
                key = sha256(raw).digest()
                if not side:
                    current.append((key,row))
                elif key != current[n][0]:
                    changes.append(n)
                    assert current[n][1] == row and not status
                digests[side].update(key + bytes([status]) + sha256(err).digest())
                accepted[side] += not status
                n += 1
        assert n == 31155
        print("archived" if side else "current", n, accepted[side], digests[side].hexdigest())
    assert changes == [90] and accepted == [851,851]
    assert digests[1].hexdigest() == wanted != digests[0].hexdigest()
    print("only changed input",changes[0])


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("counter", type=Path, help="trusted plain counter-gcc with check-series")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        audit(args.counter.resolve(strict=True),Path(work))
