"""Price C generation and object compilation independently with the grid binaries."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import open_time as trial
import local_cost as prior
from local_cost import price

SEEDS = (201804, 201805)
MODES = {"base": "window", "local": "local", "defer": "defer"}


def compiler(mode):
    return trial.open_scan.compiler(MODES[mode])


@contextmanager
def costs():
    with patch.multiple(prior, SEEDS=SEEDS, MODES=MODES, compiler=compiler), prior.costs():
        yield


def audit(target, root):
    objects = machine = None
    for name, seed, timed in zip(trial.DIRS, SEEDS, trial.SEEDS, strict=True):
        with costs():
            env, groups = price.replay(target/name, seed)
        with trial.experiment():
            host, builds, _ = trial.rt.replay(root/name, timed)
        assert env["machine"] == host and (machine is None or machine == host)
        expected = {f"{cc}:{task}:{v}": builds[cc, task, m]["object_hash"]
                    for cc in trial.rt.CC for task in trial.rt.TASKS for v, m in MODES.items()}
        assert env["objects_sha"] == expected and (objects is None or objects == expected)
        objects, machine = expected, host
        print("seed", seed)
        with patch.object(prior, "MODES", MODES):
            prior.report(groups)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=trial.ROOT/"cost")
    p.add_argument("--runtime", type=Path, default=trial.ROOT)
    p.add_argument("--new", type=Path)
    p.add_argument("--second", action="store_true")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        p.error("keep assertions, use --second with --new, choose a fresh path")
    if args.new:
        with costs():
            seed = SEEDS[args.second]
            price.collect(args.new, seed)
            prior.report(price.replay(args.new, seed)[1])
    else:
        audit(args.root, args.runtime)
