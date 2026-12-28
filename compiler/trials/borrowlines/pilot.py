"""Preflight the unedited benchmark adapters and two fully specified repairs."""
import sys
from pathlib import Path

from common import TASKS, ROOT, manifest, save, batch, single
from drafts import FAILED, blocks, complete, correct, render, reference, expression
import bench


def check(kit, san):
    bench.configure()
    total = 0
    for task in TASKS:
        draft = complete(task, blocks(task))
        replies = batch(kit, draft)
        assert replies == [single(kit,t) for t in draft]
        assert [i for i,r in enumerate(replies) if r != "0"] == list(FAILED[task])
        good = correct(task)
        assert batch(kit, good)==["0"]*8
        for i, text in enumerate(good):
            status = bench.judge.grade(kit, task, i, text, san)
            assert status == dict(status="ok", index=8938), status
            # A global replacement of reads by their value before the step is legal but wrong.
            wrong = reference(task, i)[:-1]+[expression(task, i, "p", "old", "old")]
            program = render(task, i, wrong)
            status = bench.judge.grade(kit, task, i, program, san)
            assert status == dict(status="wrong", index=0), status
            total += 1
    print("verified", total, "repairs and", total, "stale reads, both compilers, sanitizer", san)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)!=3 or sys.argv[2] not in ("init", "check", "san"):
        raise SystemExit("use kit and init/check/san")
    kit = Path(sys.argv[1]).resolve()
    signature = manifest(kit)
    check(kit, sys.argv[2]=="san")
    if sys.argv[2]=="init":
        save(bench.PILOT, {task:[correct(task)] for task in TASKS})
        save(ROOT/"sealed.json", dict(kit=signature))
