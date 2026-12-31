"""Evaluate the reviewed, frozen transcripts against the independent hidden oracle."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from judge import ROOT, trial, data, build, run
from records import records, seats


def solutions(task):
    seen = set()
    for seat, rows in records().items():
        if seats()[seat][0] != task:
            continue
        for row in rows[1:]:
            src = ROOT / "submissions" / row["file"]
            digest = sha256(src.read_bytes()).hexdigest()
            assert digest == row["digest"]
            if digest not in seen:
                yield src, digest, row["answer"].startswith("Принято.")
            seen.add(digest)


def evaluate(task, a3, a4):
    examples = list(data(task, True))
    small = [e for e in examples if len(e[1]) <= 8193]
    for src, digest, ok in solutions(task):
        checks = []
        if ok:
            with tempfile.TemporaryDirectory() as work:
                tmp = Path(work)
                for tag, tool in (("owner", [a4]), ("python", [a3, "--stream"])):
                    unit = run([*tool, "--emit-c", src])
                    commands = [("gcc", False, 4096), ("clang", False, 4096),
                                ("gcc", True, 4096), ("clang", True, 4096),
                                ("gcc", False, 17), ("gcc", False, 1)]
                    for cc, san, block in commands:
                        exe = tmp / f"{tag}-{cc}-{block}-{san}"
                        extra = [] if block == 4096 else [f"-DNOVA_STREAM_BLOCK={block}"]
                        build(exe, unit, cc, san, extra)
                        result = trial(exe, examples if block == 4096 else small,
                                       all_inputs=(block == 4096 and not san and cc == "gcc"))
                        checks.append(dict(backend=tag, c11=sha256(unit).hexdigest(),
                                           cc=cc, san=san, block=block, result=result))
        checked = ok and all(isinstance(c["result"], int) for c in checks)
        print(json.dumps(dict(task=task, file=src.name, digest=digest, correct=checked,
                              checks=checks), sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("nova", type=Path)
    parser.add_argument("stream", type=Path)
    parser.add_argument("--tasks", default="SUN")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    for item in args.tasks:
        evaluate(item, args.nova.absolute(), args.stream.absolute())
