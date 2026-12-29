"""Re-run the front end, then compile and test every admitted program, including stale ones."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cards import digest, schedule
from forge import build
from qualify import judge
from records import capture, count, save_csv
from wq_seal import verify


def check(vectors, output):
    verify()
    files, attempts, sessions = capture()
    output.mkdir()
    save_csv(output / "attempts.csv", attempts)
    save_csv(output / "actions.csv", list(count()))
    with (output / "checks.jsonl").open("x") as f, TemporaryDirectory() as work:
        for i, ((task, b, sha), src) in enumerate(files.items()):
            info = {}
            for mode in ("native", "asan_ubsan"):
                exe = Path(work) / mode
                build(exe, task, b, "nova", src, san=mode != "native")
                info[mode] = judge(exe, task, b, vectors)
                exe.unlink()
            entry = [task, b, sha, info]
            print(json.dumps(entry), file=f, flush=True)
            correct = all(all(v == "ok" for v in m.values()) for m in info.values())
            print(i + 1, len(files), task, b, sha[:10], correct, flush=True)
    for seat in schedule():
        s = sessions[seat]
        for task, raw in s.commits.items():
            assert files[task, s.group, digest(raw)] == raw


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("vectors", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    check(args.vectors, args.output)
