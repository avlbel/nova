"""Reissue actual retries and, separately, test a local explicit-block expansion."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from retry_if import LIVE, SEATS, digest, edit, explicit, read_log, source
from forge import build
from qualify import judge


def programs(records):
    assert [r["seat"] for r in records] == list(SEATS)
    for row in records:
        seat = row["seat"]
        first, retry = read_log(LIVE,seat)[1:3]
        before, after = [edit("Q",source("Q",-1),e["args"][1]) for e in (first,retry)]
        nested = explicit(before.decode()).encode()
        assert [digest(x) for x in (before,nested,after)] == row["module_sha256"]
        yield seat, "explicit", nested
        yield seat, "actual", after


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("vectors",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = json.loads(Path(__file__).with_name("results.json").read_text())["pairs"]
    good = True
    for seat,kind,raw in programs(rows):
        for san in (False, True):
            with TemporaryDirectory() as work:
                exe = Path(work)/"trial"
                build(exe,"Q",-1,"nova",raw,san=san)
                results = judge(exe,"Q",-1,args.vectors)
                print(json.dumps([seat,kind,digest(raw),"san" if san else "native",results]),flush=True)
                good &= results == dict(probe="ok",short="ok",wide="ok",churn="ok")
    assert good


if __name__ == "__main__":
    main()
