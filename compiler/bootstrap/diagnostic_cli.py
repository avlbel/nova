"""Independent CLI comparison on edits after a full B4 generator build."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import audit_cli as cli
from bind_ref import Outside, Reference
import host
import verify as v
import whole_host


def cases(root, runs, shard, shards):
    excluded = 0
    digest = sha256()
    total = 0
    for i, job in enumerate(cli.jobs(True)):
        if i % shards != shard:
            continue
        total += 1
        key, raw, mode, diag = job
        try:
            Reference(raw.decode())
        except v.Error:
            pass  # Syntax errors remain in the comparison.
        except Outside as err:
            # Unsupported conditional bindings are not silently discarded.
            # Require both private parsers to stop at a binding site.
            path = root / "run/sample.nova"
            path.write_bytes(raw)
            a, b = [cli.call(script, root, mode, diag) for script in runs[1:]]
            assert a == b and a[0] == 1 and not a[1] and not a[3], (i, key, err, a, b)
            if diag:
                d = json.loads(a[2])
                assert d["code"] == "E_B4"
                pos = d["pos"]
            else:
                text = a[2].decode()
                assert ": E_B4: " in text
                pos = text.split(": E_B4: ")[0].removeprefix("sample.nova: ")
            assert pos in {
                p for word, p in v.Parser(raw.decode()).items if word == "let"
            }, (i, key, pos)
            assert path.read_bytes() == raw
            cli.digest(digest, (i, *key, raw, mode, diag, *a))
            excluded += 1
            continue
        yield job
    assert total == len(range(shard, 33884, shards))
    print(
        "group",
        shard,
        shards,
        "total",
        total,
        "outside",
        excluded,
        digest.hexdigest(),
        flush=True,
    )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--shards", type=int, default=8)
    opt.add_argument("--first", type=int, default=0)
    opt.add_argument("--stop", type=int)
    args = opt.parse_args()
    stop = args.shards if args.stop is None else args.stop
    assert 0 <= args.first < stop <= args.shards <= 33884
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runs = [host.build(root / "python", None)]
        for cc in ("gcc", "clang"):
            runs.append(whole_host.build(root / cc, cc))
        for index in range(args.first, stop):
            directory = root / str(index)
            directory.mkdir()
            cli.audit(
                directory,
                False,
                0,
                1,
                0,
                None,
                runs,
                cases(directory, runs, index, args.shards),
            )


if __name__ == "__main__":
    main()
