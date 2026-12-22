"""Cross the previous CLI against selection plus a fast-path count proof."""

import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import select_cli as old
import tally_check as checks

VARIANT = "guardless"


class Commands(old.Commands):
    base = "eb67606154cacf5133f557bf820203db5a03d78c"
    new = "5f00c9fb6e669c967edac7cdbc861897501e4cca"
    changed = ("changes",)

    def options(self, mode):
        return ["--ir-fusion", "select"] + (["--ir-count"] if mode == "select" else [])

    def expected(self, text):
        return checks.generate(text, VARIANT)[0].encode()

    def emit(self, text, variant):
        assert variant == VARIANT
        (rc, out, err), _ = self.invoke(text, "select", inspect=True)
        assert not rc and not err
        info = json.loads(out)["work"]["ir"]["fusion"]
        (rc, code, err), _ = self.invoke(text, "select")
        assert not rc and not err and code == self.expected(text)
        return code.decode(), info.get("count_site")


class Audit(Commands):
    def __init__(self, tmp, kind):
        super().__init__(tmp)
        self.kind = kind

    def options(self, mode):
        fusion = ["--ir-fusion", "select"] if self.kind != "count" else []
        return fusion + (["--ir-count"] if self.kind != "fusion" else [])


def audit(tmp, kind):
    cli = Audit(tmp, kind)
    counts = Counter()
    for name, library, text in old.corpus(True, Commands.base):
        applies = kind == "both" and library and text == old.CHANGES
        for inspect in (False, True):

            def get(mode, json_error=True):
                return cli.invoke(text, mode, library, inspect, json_error)[0]

            before, after = get("base"), get("plain")
            rc, out, err = after
            if not applies:
                assert before == after, (name, library, kind, inspect)
                if rc:
                    assert get("base", False) == get("plain", False)
            else:
                assert (
                    before != after
                    and rc == before[0] == 0
                    and not err
                    and not before[2]
                )
                if inspect:
                    report = json.loads(out)
                    assert report["work"]["ir"]["fusion"].pop("count_site") == "20:17"
                    assert report == json.loads(before[1])
                else:
                    assert before[1] == checks.generate(text)[0].encode()
                    assert out == cli.expected(text)
        counts["error" if rc else "count" if applies else "same"] += 1
    print(kind, dict(counts))
    n = int(kind == "both")
    assert counts == Counter(error=104, same=132 - n, count=n)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, default=old.HERE / "tally_cli19")
    p.add_argument("--repeat", type=int, default=0)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--new", type=Path)
    options.add_argument("--corpus", choices=("fusion", "count", "both"))
    for opt in ("match", "check", "sanitize"):
        options.add_argument("--" + opt, action="store_true")
    args = p.parse_args()
    root = args.new or args.folder
    seed = 2015233 + args.repeat
    if args.corpus or args.new or args.match or args.check or args.sanitize:
        with TemporaryDirectory() as work:
            tmp = Path(work)
            if args.corpus:
                audit(tmp, args.corpus)
            else:
                cli = Commands(tmp)
                if args.check or args.sanitize:
                    checks.verify(tmp, cli.emit, (VARIANT,), args.sanitize)
                else:
                    old.collect(cli, root, seed, args.match)
    if not (args.check or args.sanitize or args.corpus):
        old.report(root, seed, Commands)
