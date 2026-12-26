"""Reissue the six preselected modules with instrumented old and new parsers."""

from hashlib import sha256
from importlib import import_module
from pathlib import Path
import tempfile

import direct_cli
import direct_sites
import snapshot_cli as cli


def check(root):
    envs = direct_cli.study.install(root, cli.KEYS, sanitize=True)
    reference = (cli.HERE / "diagnostic-results/record-module-cli.txt").read_text().splitlines()
    results = []
    for name in direct_sites.KNOWN:
        text = import_module(name).program()
        for key in envs:
            (root / key / "sample.nova").write_text(text)
        for option in (("--emit-c",), ("--inspect", "--compact-json")):
            for suffix in ((), ("--opt-ir",)):
                flags = option + suffix
                replies = {k: cli.execute(root / k, flags, env) for k, env in envs.items()}
                reply = replies["python"]
                assert reply[0] == "ok" and all(row == reply for row in replies.values()), (name, flags)
                row = " ".join((name, *flags, reply[0], str(len(reply[2])), sha256(reply[2]).hexdigest()))
                results.append(row)
                print(row, flush=True)
    assert len(results) == 24 and results == reference[4:]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
